package dev.piclient;

import com.mojang.serialization.Lifecycle;
import dev.piclient.mixin.MinecraftAccessor;
import java.nio.file.Files;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.function.Function;
import net.minecraft.SharedConstants;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.WorldStem;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.level.TicketType;
import net.minecraft.server.packs.repository.PackRepository;
import net.minecraft.server.packs.repository.ServerPacksSource;
import net.minecraft.world.level.ChunkPos;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.level.storage.LevelSummary;
import net.minecraft.world.level.storage.WorldData;
import net.minecraft.world.level.storage.LevelStorageSource.LevelStorageAccess;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.Vec3;

/**
 * The world of the place on the title screen, loaded while that is still open. Nobody is in it, so the game keeps it
 * paused. Only worlds that open without any question are loaded like this; {@link Enter} opens all others the usual way.
 */
public final class Backstage {
    /** What Minecraft.doWorldLoad does right now: the usual, only starting the world, or only joining it. */
    public enum Part { ALL, LOAD, JOIN }

    /** Someone appears here instead of where they left. */
    record Spot(String dimension, Vec3 at, float yaw) {}

    /** The same in the world itself. */
    public record Landing(ServerLevel level, Vec3 at, float yaw) {}

    private static final long ENOUGH = 700L << 20; // of memory for a world and the title screen
    private static final int CALM = 10; // ticks, in case you look through your places
    /** The launcher takes you somewhere else at once. */
    private static final boolean PASSING = Arrays.stream(FabricLoader.getInstance().getLaunchArguments(true)).anyMatch(a -> a.startsWith("--quickPlay") || a.equals("--server"))
            || !System.getProperty("piclient.join", "").isEmpty();
    private static final int AROUND = 6; // chunks

    private static Part part = Part.ALL;
    private static Thread reader;
    private static volatile boolean unwanted;
    private static final Set<String> REFUSED = new HashSet<>();
    private static LevelStorageAccess access;
    private static PackRepository packs;
    private static WorldStem stem;
    private static IntegratedServer server;
    private static IntegratedServer closing;
    private static boolean started; // the title screen was there
    private static String world = "";
    private static boolean warm;
    private static volatile boolean back; // into a mini world, to where you quit
    private static String next = "";
    private static int calm;
    private static final Map<UUID, Spot> SPOTS = new ConcurrentHashMap<>();
    private static volatile Spot first;

    private Backstage() {}

    public static Part part() {
        return part;
    }

    public static IntegratedServer server() {
        return server;
    }

    /** It is there and can be joined at once. */
    static boolean ready(String name) {
        return server != null && world.equals(name) && server.isReady();
    }

    /** It can still become ready. */
    static boolean coming(String name) {
        return !REFUSED.contains(name);
    }

    static void tick(Minecraft mc) {
        if (mc.level != null) {
            calm = 0;
            REFUSED.clear(); // it can be another one afterwards
            if (server != null) {
                forget(); // it is an ordinary world now
            }
            return;
        }
        if (!Enter.on()) {
            SPOTS.clear(); // whoever didn't come has no place in the next world
        }
        Screen screen = Compat.screen(mc);
        started |= screen instanceof TitleScreen;
        Place3d.Home home = Lobby.open() || screen instanceof ScenesScreen || !started && !PASSING ? Scene.coming() : null;
        if (closing != null) {
            if (!closing.isShutdown()) {
                return; // not two at the same time
            }
            closing = null;
        }
        if (server != null) {
            if (home != null && !home.world().equals(world) && !Enter.on()) {
                leave(mc, false);
            } else if (!warm && server.isReady() && home != null) {
                warm = true;
                IntegratedServer to = server;
                to.execute(() -> warm(to, home));
            }
            return;
        }
        calm = home == null || !home.world().equals(next) ? 0 : calm + 1;
        next = home == null ? "" : home.world();
        if (home == null || reader != null || REFUSED.contains(home.world()) || mc.getSingleplayerServer() != null) {
            return;
        }
        if (Enter.on() || (calm >= CALM || !started) && Feature.READY_WORLD.on() && Runtime.getRuntime().maxMemory() >= ENOUGH) {
            read(mc, home.world(), Settings.scene);
        }
    }

    private static void read(Minecraft mc, String name, String scene) {
        unwanted = false;
        reader = new Thread(() -> {
            LevelStorageAccess opened = null;
            WorldStem made = null;
            PackRepository chosen = null;
            boolean again = false;
            try {
                if (MiniWorld.is(name)) {
                    MiniWorld.Opened mini = MiniWorld.open(mc, scene);
                    if (mini != null) {
                        opened = mini.access();
                        chosen = mini.packs();
                        made = mini.stem();
                        again = mini.back();
                    }
                } else {
                    opened = mc.getLevelSource().validateAndCreateAccess(name);
                    chosen = ServerPacksSource.createPackRepository(opened);
                    if (!Files.exists(opened.getLevelPath(LevelResource.MAP_RESOURCE_FILE))) {
                        made = Compat.readWorld(mc, opened, chosen, false);
                    }
                }
            } catch (Exception e) {
                Lobby.LOG.info("Lobby: the world {} can't wait behind the title screen: {}", name, e.toString());
            } catch (OutOfMemoryError e) {
                Lobby.LOG.warn("Lobby: not enough memory for a world behind the title screen");
            }
            LevelStorageAccess with = opened;
            PackRepository repository = chosen;
            WorldStem found = made;
            boolean known = again;
            mc.execute(() -> begin(mc, name, with, repository, found, known));
        }, "Pi Client world");
        reader.setDaemon(true);
        reader.start();
    }

    /** A world of this very version that nobody has to be warned about. */
    static boolean plain(LevelSummary about) {
        return about.isCompatible() && !about.backupStatus().shouldBackup() && !about.requiresManualConversion()
                && about.levelVersion().minecraftVersionName().equals(SharedConstants.getCurrentVersion().name());
    }

    static WorldStem plain(WorldStem stem, Function<WorldStem, WorldData> data) {
        if (data.apply(stem).worldGenSettingsLifecycle() == Lifecycle.stable()) {
            return stem;
        }
        stem.close();
        return null;
    }

    private static void begin(Minecraft mc, String name, LevelStorageAccess with, PackRepository repository, WorldStem found, boolean again) {
        reader = null;
        boolean free = mc.level == null && mc.getSingleplayerServer() == null && !unwanted;
        if (found == null || !free) {
            back = false;
            if (found == null) {
                REFUSED.add(name);
            } else {
                found.close();
            }
            if (with != null) {
                with.safeClose();
            }
            return;
        }
        access = with;
        packs = repository;
        stem = found;
        world = name;
        back = again;
        warm = false;
        load(mc, Part.LOAD);
        server = mc.getSingleplayerServer();
        Lobby.LOG.info("Lobby: the world {} waits behind the title screen", name);
    }

    private static void load(Minecraft mc, Part what) {
        part = what;
        try {
            Compat.openWorld(mc, access, packs, stem, MiniWorld.is(world) && !back);
        } finally {
            part = Part.ALL;
        }
    }

    /** Joins the world that waits. The game shows its loading screen then, which {@link Enter} draws over. */
    static void join(Minecraft mc) {
        if (MiniWorld.is(world)) {
            MiniWorld.entered(access);
        }
        load(mc, Part.JOIN);
    }

    private static void forget() {
        access = null;
        packs = null;
        stem = null;
        server = null;
        world = "";
    }

    /** Before the game does something else with worlds. wait: until its files are free again. */
    public static void leave(Minecraft mc, boolean wait) {
        if (part != Part.ALL || mc.level != null) {
            return;
        }
        calm = 0;
        if (reader != null) {
            unwanted = true;
            if (wait) {
                mc.managedBlock(() -> reader == null);
            }
        }
        IntegratedServer old = server;
        if (old == null) {
            return;
        }
        forget();
        if (mc.getSingleplayerServer() == old) {
            ((MinecraftAccessor) mc).piclient$server(null);
            ((MinecraftAccessor) mc).piclient$local(false);
        }
        closing = old;
        old.halt(false);
        if (wait) {
            mc.managedBlock(old::isShutdown);
        }
        Lobby.LOG.info("Lobby: the world behind the title screen is closed");
    }

    /** Loads what is around the place, so that it can be sent at once. */
    private static void warm(IntegratedServer to, Place3d.Home home) {
        if (MiniWorld.is(home.world())) {
            MiniWorld.settle(to, home, back);
        }
        ServerLevel level = level(to, home.dimension());
        if (level != null) {
            ChunkPos middle = new ChunkPos((int) Math.floor(home.x()) >> 4, (int) Math.floor(home.z()) >> 4);
            int far = Math.min(AROUND, Minecraft.getInstance().options.renderDistance().get());
            level.getChunkSource().addTicketAndLoadWithRadius(TicketType.PLAYER_SPAWN, middle, far)
                    .thenRun(() -> Lobby.LOG.info("Lobby: the place in that world is loaded"));
        }
    }

    /** You appear where you quit the last time. */
    static boolean back() {
        return back;
    }

    // Where players appear

    static void spots(Map<UUID, Spot> spots, Spot middle) {
        SPOTS.clear();
        SPOTS.putAll(spots);
        first = middle;
    }

    /** Where this player appears, only once. Null: where they left. */
    public static Landing landing(MinecraftServer of, UUID who) {
        Spot spot = SPOTS.isEmpty() ? null : SPOTS.remove(who);
        if (spot != null && back) { // you are where you quit, and the others next to you
            ServerPlayer host = who.equals(Minecraft.getInstance().getUser().getProfileId()) ? null : of.getPlayerList().getPlayer(Minecraft.getInstance().getUser().getProfileId());
            if (host == null) {
                return null;
            }
            Vec3 at = safe(host.level(), host.position().add(spot.at.subtract(first.at)), 1);
            at = at == null ? safe(host.level(), host.position(), 1) : at;
            return at == null ? null : new Landing(host.level(), at, host.getYRot());
        }
        ServerLevel level = spot == null ? null : level(of, spot.dimension);
        if (level == null) {
            return null;
        }
        Vec3 at = !of.isSameThread() ? spot.at : safe(level, spot.at, spot.at.equals(first.at) ? 8 : 1);
        if (at == null) {
            at = safe(level, first.at, 8); // at the same spot is better than in a wall or a tree
        }
        return at == null ? null : new Landing(level, at, spot.yaw);
    }

    private static ServerLevel level(MinecraftServer of, String dimension) {
        Identifier id = Identifier.tryParse(dimension);
        return id == null ? null : of.getLevel(ResourceKey.create(Registries.DIMENSION, id));
    }

    /** The world can have changed since the place was captured. Returns null if nobody could stand there. */
    private static Vec3 safe(ServerLevel level, Vec3 at, int most) {
        for (int up = 0; up <= most; up++) {
            AABB body = new AABB(at.x - 0.3, at.y + up + 0.01, at.z - 0.3, at.x + 0.3, at.y + up + 1.8, at.z + 0.3);
            if (level.noCollision(body) && !level.containsAnyLiquid(body)) {
                return level.noCollision(body.expandTowards(0, -4 - up, 0)) ? null : at.add(0, up, 0);
            }
        }
        return null;
    }

    static boolean exists(Minecraft mc, String name) {
        return !name.isEmpty() && !MiniWorld.is(name) && mc.getLevelSource().levelExists(name);
    }
}
