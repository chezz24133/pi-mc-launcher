package dev.piclient;

import com.mojang.authlib.exceptions.AuthenticationException;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.pipeline.TextureTarget;
import com.mojang.blaze3d.platform.InputConstants;
import com.mojang.blaze3d.platform.NativeImage;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.serialization.Dynamic;
import dev.piclient.mixin.DoorsAccessor;
import dev.piclient.mixin.PublishedAccessor;
import dev.piclient.mixin.WorldOpenFlowsInvoker;
import io.netty.channel.ChannelFuture;
import io.netty.channel.local.LocalServerChannel;
import java.nio.ByteBuffer;
import java.nio.file.Path;
import java.util.List;
import java.util.function.BiConsumer;
import java.util.function.Function;
import java.util.stream.Stream;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.registries.Registries;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.WorldLoader;
import net.minecraft.server.WorldStem;
import net.minecraft.server.packs.repository.PackRepository;
import net.minecraft.world.Difficulty;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.LevelSettings;
import net.minecraft.world.level.WorldDataConfiguration;
import net.minecraft.world.level.gamerules.GameRules;
import net.minecraft.world.level.levelgen.WorldDimensions;
import net.minecraft.world.level.levelgen.WorldOptions;
import net.minecraft.world.level.storage.LevelStorageSource.LevelStorageAccess;
import net.minecraft.world.level.storage.PrimaryLevelData;
import net.minecraft.world.level.storage.WorldData;
import org.lwjgl.system.MemoryStack;
import org.lwjgl.system.MemoryUtil;
import org.lwjgl.util.tinyfd.TinyFileDialogs;

/** What is named or placed differently between Minecraft versions. This one is for 1.21.11. */
public final class Compat {
    public static final boolean SAME_KEYS_AS_1_4 = false;
    private static final boolean CAN_SCALE = Stream.of("iris", "vivecraft", "distanthorizons").noneMatch(FabricLoader.getInstance()::isModLoaded);
    /** The effect GameRendererBloomMixin runs, or null. */
    public static Identifier bloom;

    private Compat() {}

    /** In the browser. */
    static void openPage(String address) {
        net.minecraft.util.Util.getPlatform().openUri(java.net.URI.create(address));
    }

    /** Or a file, in the program for it. */
    static void openFolder(Path folder) {
        net.minecraft.util.Util.getPlatform().openPath(folder);
    }

    /** The system's own window for that. ending: null for every file. done: on any thread, with the file, or with what went wrong. */
    static void chooseFile(Minecraft mc, String title, String ending, BiConsumer<Path, String> done) {
        Tunnel.start("file window", () -> { // it waits until the window is closed
            String chosen;
            long asked = System.nanoTime();
            try (MemoryStack stack = MemoryStack.stackPush()) {
                chosen = TinyFileDialogs.tinyfd_openFileDialog(title, null, ending == null ? null : stack.pointers(stack.UTF8("*." + ending)),
                        ending == null ? null : "Pi Client emote", false);
            } catch (RuntimeException | LinkageError e) {
                done.accept(null, e.toString());
                return;
            }
            boolean never = chosen == null && System.nanoTime() - asked < 300_000_000L; // nobody is that quick
            done.accept(chosen == null ? null : Path.of(chosen), never ? "it closed at once" : "");
        });
    }

    public static String graphics() {
        return RenderSystem.getDevice().getRenderer();
    }

    public static int refreshRate(Minecraft mc) {
        return mc.getWindow().getRefreshRate();
    }

    static RenderTarget mainTarget(Minecraft mc) {
        return mc.getMainRenderTarget();
    }

    static RenderTarget newTarget(RenderTarget full, int w, int h) {
        return new TextureTarget("Pi Client 3D", w, h, true);
    }

    /** Shader and VR mods bring their own way to draw the world. */
    public static boolean canScale() {
        return CAN_SCALE;
    }

    public static InputConstants.Key key(int key) {
        return InputConstants.Type.KEYSYM.getOrCreate(key);
    }

    public static Screen screen(Minecraft mc) {
        return mc.screen;
    }

    public static void setScreen(Minecraft mc, Screen screen) {
        mc.setScreen(screen);
    }

    public static boolean hudHidden(Minecraft mc) {
        return mc.options.hideGui;
    }

    public static boolean isKeyDown(Minecraft mc, int key) {
        return InputConstants.isKeyDown(mc.getWindow(), key);
    }

    public static Camera camera(Minecraft mc) {
        return mc.gameRenderer.getMainCamera();
    }

    public static long dayTime(Minecraft mc) {
        return mc.level.getDayTime();
    }

    public static void showMessage(Minecraft mc, Component text) {
        mc.player.displayClientMessage(text, false);
    }

    /** Typed letters always arrive in this version. */
    public static void setTyping(Minecraft mc, Object owner, boolean on) {}

    public static void setBloom(Minecraft mc, Identifier effect) {
        bloom = effect;
    }

    /** Tells Mojang that this player signs in to the friends server, the same as joining a Minecraft server. */
    static void proveLogin(Minecraft mc, String proof) throws AuthenticationException {
        mc.services().sessionService().joinServer(mc.getUser().getProfileId(), mc.getUser().getAccessToken(), proof);
    }

    /** The same as "Open to LAN", without commands for the guests. */
    static boolean publish(IntegratedServer server, int port) {
        return server.publishServer(server.getDefaultGameType(), false, port);
    }

    /** 1.21.11 can't do it by itself, so this closes what publishServer opened. Your own connection is not one of these doors. */
    static void unpublish(IntegratedServer server) {
        List<ChannelFuture> doors = ((DoorsAccessor) server.getConnection()).piclient$channels();
        synchronized (doors) {
            doors.removeIf(door -> {
                if (door.channel() instanceof LocalServerChannel) {
                    return false;
                }
                door.channel().close();
                return true;
            });
        }
        PublishedAccessor open = (PublishedAccessor) server;
        if (open.piclient$pinger() != null) {
            open.piclient$pinger().interrupt();
            open.piclient$pinger(null);
        }
        open.piclient$port(-1);
    }

    static void upload(int slot, ByteBuffer bytes, int w, int h) {
        RenderSystem.getDevice().createCommandEncoder().writeToTexture(
                Minecraft.getInstance().getTextureManager().getTexture(pictureTexture(slot)).getTexture(), bytes, NativeImage.Format.RGBA, 0, 0, 0, 0, w, h);
    }

    static void upload(int slot, int[] colors, int w, int h) {
        ByteBuffer bytes = bytes(colors);
        try {
            upload(slot, bytes, w, h);
        } finally {
            MemoryUtil.memFree(bytes);
        }
    }

    /** A picture of a call: slot is from 0 to 7, 8 for the video, or -1 for plain white. */
    static Identifier pictureTexture(int slot) {
        return Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "textures/call/" + (slot < 0 ? "plain" : slot) + ".png");
    }

    private static ByteBuffer bytes(int[] colors) {
        ByteBuffer bytes = MemoryUtil.memAlloc(colors.length * 4);
        for (int i = 0; i < colors.length; i++) {
            bytes.putInt(i * 4, Integer.reverseBytes(colors[i] << 8 | 255)); // red comes first in memory
        }
        return bytes;
    }

    static EntityType<?> playerType() {
        return EntityType.PLAYER;
    }

    static boolean loading(Minecraft mc) {
        return mc.getOverlay() != null;
    }

    /** For a skin of which every pixel is there or not. */
    public static RenderType solid(Identifier texture) {
        return RenderTypes.entityCutoutNoCull(texture);
    }

    /** Null: opening it would ask something first. On a thread of its own. mini: it is one of ours, which nobody has to be warned about. */
    static WorldStem readWorld(Minecraft mc, LevelStorageAccess access, PackRepository packs, boolean mini) throws Exception {
        Dynamic<?> data = access.getDataTag();
        if (!Backstage.plain(access.getSummary(data))) {
            return null;
        }
        WorldStem stem = mc.createWorldOpenFlows().loadWorldStem(data, false, packs);
        return mini ? stem : Backstage.plain(stem, WorldStem::worldData);
    }

    static void openWorld(Minecraft mc, LevelStorageAccess access, PackRepository packs, WorldStem stem, boolean fresh) {
        mc.doWorldLoad(access, packs, stem, fresh);
    }

    /** A new world in creative mode, with cheats. */
    static WorldStem newWorld(Minecraft mc, PackRepository packs, String name, Function<HolderLookup.Provider, WorldDimensions> dimensions) throws Exception {
        LevelSettings settings = new LevelSettings(name, GameType.CREATIVE, false, Difficulty.NORMAL, true, new GameRules(WorldDataConfiguration.DEFAULT.enabledFeatures()), WorldDataConfiguration.DEFAULT);
        WorldOptions options = new WorldOptions(0, false, false);
        return ((WorldOpenFlowsInvoker) mc.createWorldOpenFlows()).piclient$load(new WorldLoader.PackConfig(packs, WorldDataConfiguration.DEFAULT, false, false), all -> {
            WorldDimensions made = dimensions.apply(all.datapackWorldgen());
            WorldDimensions.Complete done = made.bake(all.datapackDimensions().lookupOrThrow(Registries.LEVEL_STEM));
            return new WorldLoader.DataLoadOutput<>((WorldData) new PrimaryLevelData(settings, options, done.specialWorldProperty(), done.lifecycle()), done.dimensionsRegistryAccess());
        }, WorldStem::new);
    }

    static void setTime(IntegratedServer server, int time) {
        server.overworld().setDayTime(time);
    }
}
