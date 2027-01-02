package dev.piclient;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.google.gson.reflect.TypeToken;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.world.level.storage.LevelResource;
import net.minecraft.world.phys.Vec3;
import org.joml.Vector3fc;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** Places you saved, for each world and server. They stay on this computer, in config/pi-client-places.json. */
public final class Places {
    static final int LONGEST_NAME = 24;
    private static final int[] COLORS = {0xFFFF8A3D, 0xFF3DB2FF, 0xFF5FCB64, 0xFFF2C230, 0xFFB07CFF, 0xFFF0467A, 0xFFFFFFFF};
    private static final int DEATH_COLOR = 5;
    private static final String LEFT = "Where you left";
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();
    private static final Path FILE = FabricLoader.getInstance().getConfigDir().resolve("pi-client-places.json");

    private static Map<String, List<Place>> all;
    private static List<Place> here = List.of();
    private static Object level;

    static final class Place {
        String name = "";
        String dimension = "";
        int x;
        int y;
        int z;
        int color;
        boolean shown = true;
        /** Set by dying. The next death moves it, unless it was renamed. */
        boolean death;

        int rgb() {
            return COLORS[Math.floorMod(color, COLORS.length)];
        }

        boolean inSight(Minecraft mc) {
            return dimension.equals(dimension(mc));
        }

        double distance(Vec3 from) {
            return Math.sqrt(from.distanceToSqr(x + 0.5, y + 1, z + 0.5));
        }

        /** How far it is, or in which dimension. */
        String where(Minecraft mc) {
            if (inSight(mc)) {
                return meters(distance(mc.player.position()));
            }
            return dimension.substring(dimension.indexOf(':') + 1).replace('_', ' ');
        }
    }

    private Places() {}

    static void tick(Minecraft mc) {
        if (mc.level != level) {
            level = mc.level;
            here = level == null ? List.of() : load().computeIfAbsent(world(mc), key -> new ArrayList<>());
        }
    }

    /** The places in this world, in every dimension. */
    static List<Place> here() {
        return here;
    }

    /** When it is not known where you are. */
    static final String OTHER = "other";

    static String world(Minecraft mc) {
        IntegratedServer own = mc.getSingleplayerServer();
        if (own != null) {
            return "world " + folder(own);
        }
        ServerData server = mc.getCurrentServer();
        return server == null ? OTHER : "server " + server.ip.toLowerCase(Locale.ROOT);
    }

    static String folder(IntegratedServer own) {
        return own.getWorldPath(LevelResource.ROOT).toAbsolutePath().normalize().getFileName().toString();
    }

    static String dimension(Minecraft mc) {
        return mc.level.dimension().identifier().toString();
    }

    static Place add(Minecraft mc) {
        int number = 1;
        while (taken("Place " + number)) {
            number++;
        }
        Place place = new Place();
        place.name = "Place " + number;
        place.color = (number - 1) % COLORS.length;
        put(place, mc);
        return place;
    }

    private static boolean taken(String name) {
        return here.stream().anyMatch(p -> p.name.equals(name));
    }

    /** Where you were before you came from the title screen to another place. The next time moves it, unless it was renamed. */
    static void left(Minecraft mc, String dimension, Vec3 at) {
        tick(mc);
        here.removeIf(p -> p.name.equals(LEFT));
        Place place = new Place();
        place.name = LEFT;
        place.color = 1;
        place.dimension = dimension;
        place.x = (int) Math.floor(at.x);
        place.y = (int) Math.floor(at.y);
        place.z = (int) Math.floor(at.z);
        here.addFirst(place);
        save();
    }

    static void died(Minecraft mc) {
        here.removeIf(p -> p.death);
        Place place = new Place();
        place.name = "Last death";
        place.color = DEATH_COLOR;
        place.death = true;
        put(place, mc);
    }

    private static void put(Place place, Minecraft mc) {
        tick(mc);
        place.dimension = dimension(mc);
        place.x = mc.player.getBlockX();
        place.y = mc.player.getBlockY();
        place.z = mc.player.getBlockZ();
        here.addFirst(place);
        save();
    }

    static void rename(Place place, String name) {
        if (!name.isBlank() && !name.strip().equals(place.name)) {
            place.name = name.strip();
            place.death = false;
            save();
        }
    }

    static void nextColor(Place place) {
        place.color = (place.color + 1) % COLORS.length;
        save();
    }

    static void toggle(Place place) {
        place.shown = !place.shown;
        save();
    }

    static void remove(Place place) {
        here.remove(place);
        save();
    }

    static String meters(double blocks) {
        return blocks < 1000 ? Math.round(blocks) + " m" : String.format(Locale.ROOT, "%.1f km", blocks / 1000);
    }

    /** From the camera to the screen. */
    static final class Eye {
        private final Vec3 eye;
        private final Vector3fc forward;
        private final Vector3fc up;
        private final Vector3fc left;
        private final double middleX;
        private final double middleY;
        private final double scale;

        Eye(Canvas g, Minecraft mc) {
            Camera camera = Compat.camera(mc);
            eye = camera.position();
            forward = camera.forwardVector();
            up = camera.upVector();
            left = camera.leftVector();
            middleX = g.width() / 2.0;
            middleY = g.height() / 2.0;
            scale = middleY / Math.tan(Math.toRadians(PiClient.fov() / 2));
        }

        double distance(Vec3 at) {
            return eye.distanceTo(at);
        }

        /** x and y on the screen, and how far in front of you. That is below 0 behind you, where x and y are mirrored. */
        double[] see(Vec3 at) {
            double dx = at.x - eye.x;
            double dy = at.y - eye.y;
            double dz = at.z - eye.z;
            double depth = dx * forward.x() + dy * forward.y() + dz * forward.z();
            double part = scale / (Math.abs(depth) < 0.01 ? 0.01 : depth);
            return new double[] {middleX - (dx * left.x() + dy * left.y() + dz * left.z()) * part,
                middleY - (dx * up.x() + dy * up.y() + dz * up.z()) * part, depth};
        }
    }

    /** Marks each place on the screen, where it is in the world. */
    static void draw(Canvas g, Minecraft mc) {
        Eye eye = new Eye(g, mc);
        for (Place place : here) {
            if (!place.shown || !place.inSight(mc)) {
                continue;
            }
            Vec3 at = new Vec3(place.x + 0.5, place.y + 1, place.z + 0.5);
            double[] spot = eye.see(at);
            double x = spot[0];
            double y = spot[1];
            if (spot[2] < 0.5 || x < 0 || y < 0 || x >= g.width() || y >= g.height()) {
                continue; // behind you, or outside of the screen
            }
            mark(g, (int) x, (int) y, place.rgb());
            String text = meters(eye.distance(at));
            if (Math.hypot(x - g.width() / 2.0, y - g.height() / 2.0) < 50) {
                text = place.name + " " + text;
            }
            int w = mc.font.width(text);
            int textX = (int) x - w / 2;
            g.fill(textX - 2, (int) y + 6, textX + w + 2, (int) y + 17, 0x70000000);
            g.text(mc.font, text, textX, (int) y + 8, 0xFFFFFFFF, false);
        }
    }

    /** A small diamond with a dark edge. */
    private static void mark(Canvas g, int x, int y, int color) {
        for (int row = -4; row <= 4; row++) {
            int half = 4 - Math.abs(row);
            g.fill(x - half, y + row, x + half + 1, y + row + 1, 0xC0000000);
        }
        for (int row = -3; row <= 3; row++) {
            int half = 3 - Math.abs(row);
            g.fill(x - half, y + row, x + half + 1, y + row + 1, color);
        }
    }

    private static Map<String, List<Place>> load() {
        if (all != null) {
            return all;
        }
        all = new LinkedHashMap<>();
        if (Files.exists(FILE)) {
            try {
                Map<String, List<Place>> saved = GSON.fromJson(Files.readString(FILE), new TypeToken<Map<String, List<Place>>>() {}.getType());
                if (saved != null) {
                    saved.forEach((world, places) -> all.put(world, new ArrayList<>(places.stream()
                            .filter(p -> p != null && p.name != null && p.dimension != null).toList())));
                }
            } catch (IOException | RuntimeException e) {
                LOG.warn("Could not read {}. It is kept as a .broken file", FILE, e);
                all.clear();
                try {
                    Files.move(FILE, FILE.resolveSibling(FILE.getFileName() + ".broken"), StandardCopyOption.REPLACE_EXISTING);
                } catch (IOException e2) {
                    LOG.warn("Could not rename it", e2);
                }
            }
        }
        return all;
    }

    private static void save() {
        Map<String, List<Place>> used = new LinkedHashMap<>(load());
        used.values().removeIf(List::isEmpty);
        try {
            Files.createDirectories(FILE.getParent());
            Path temp = FILE.resolveSibling(FILE.getFileName() + ".tmp");
            Files.writeString(temp, GSON.toJson(used));
            Files.move(temp, FILE, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException e) {
            LOG.warn("Could not save {}", FILE, e);
        }
    }
}
