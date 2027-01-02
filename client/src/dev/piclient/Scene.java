package dev.piclient;

import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.Stream;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Minecraft;
import org.joml.Matrix4f;
import org.lwjgl.system.MemoryUtil;

/** The 3D place behind the title screen, instead of the game's picture. It is built once and then only drawn. */
public final class Scene {
    /** In the settings instead of a file name. */
    static final String VILLAGE = "";
    static final String PICTURE = "picture";
    static final String ENDING = ".place";
    static final Path FOLDER = FabricLoader.getInstance().getConfigDir().resolve("pi-client-places");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    static final float FOV = 50;
    private static final double DOWN = Math.toRadians(6);
    private static final double SLOPE = Math.tan(Math.toRadians(FOV / 2));
    /** Where the camera is, as seen from the feet, in a usual window. */
    static final double USUAL_WAY = 4.4;
    static final double USUAL_HEIGHT = 1.8;

    private record Built(String name, Place3d place, ByteBuffer corners, boolean last) {}

    private static final AtomicReference<Built> DONE = new AtomicReference<>();
    private static volatile boolean building;
    private static volatile String problem = "";
    private static String asked; // read already, or right now
    private static volatile Read next; // to be built
    private static volatile Read known; // the last one that was read, without its blocks
    private static String wanted; // what is there or on its way
    private static String there; // what is drawn
    private static Object models; // with which it was made. Another resource pack brings other ones
    private static Place3d place;
    private static boolean broken;
    private static double way = USUAL_WAY;
    private static double height = USUAL_HEIGHT;
    private static double lookX;
    private static double fly; // from 0 to 1, see Enter
    private static float wide = FOV;
    /** For {@link PhotoScreen}: how far the camera went around the players in degrees, and whether it holds still. */
    static double orbit;
    static boolean still;

    /** Pixels for a block at the feet, where those are on the screen, and how far away. */
    record View(double scale, double floor, double far) {}

    private Scene() {}

    static boolean on() {
        return Feature.LOBBY.on() && !broken && !Settings.scene.equals(PICTURE);
    }

    /** The place is on the screen, with its own ground under the players. */
    static boolean shown() {
        return on() && place != null;
    }

    private record Read(String name, Place3d place) {}

    /** In which world the place is that you see, or null while it is not there yet. */
    static Place3d.Home home() {
        return shown() && Settings.scene.equals(there) ? coming() : null;
    }

    /** The same as soon as its file was read. */
    static Place3d.Home coming() {
        Read read = known;
        if (!on() || read == null || !read.name.equals(Settings.scene)) {
            return null;
        }
        Place3d.Home own = read.place.home;
        return own != null && !Feature.PLAY_COPY.on() && Backstage.exists(Minecraft.getInstance(), own.world()) ? own : MiniWorld.home(read.name, read.place);
    }

    static String problem() {
        return problem;
    }

    static List<String> saved() {
        try (Stream<Path> files = Files.list(FOLDER)) {
            return files.map(f -> f.getFileName().toString()).filter(f -> f.endsWith(ENDING)).sorted(Comparator.reverseOrder()).toList();
        } catch (IOException e) {
            return List.of(); // nothing saved yet
        }
    }

    static void choose(String name) {
        Settings.scene = name;
        problem = "";
        Settings.save();
    }

    static void tick(Minecraft mc) {
        if (!on() || building || mc.level != null && wanted == null) {
            return;
        }
        String name = Settings.scene;
        if (!name.equals(asked)) { // also while the game still starts, and in a world after you captured something
            asked = name;
            work(() -> next = read(name));
            return;
        }
        Object now = SceneGl.models(mc);
        if (now == null || name.equals(wanted) && (now == models || mc.level != null)) {
            return;
        }
        wanted = name;
        models = now;
        Read ready = next;
        next = null;
        work(() -> build(ready != null ? ready : read(name)));
    }

    private static void work(Runnable what) {
        building = true;
        Thread thread = new Thread(() -> {
            try {
                what.run();
            } catch (RuntimeException | OutOfMemoryError e) {
                broken = true;
                Lobby.LOG.warn("Lobby: can't build the place, so the game's picture stays", e);
            } finally {
                building = false;
            }
        }, "Pi Client place");
        thread.setDaemon(true);
        thread.setPriority(Thread.MIN_PRIORITY + 1);
        thread.start();
    }

    /** With all of its blocks. The village if that is not possible. */
    static Place3d load(String name) {
        try {
            // Only a file from the folder, whatever the settings say
            return name.equals(VILLAGE) ? Village.build() : Place3d.read(FOLDER.resolve(Path.of(name).getFileName()));
        } catch (IOException | RuntimeException e) {
            if (name.equals(VILLAGE)) {
                throw new IllegalStateException(e);
            }
            Lobby.LOG.warn("Can't load the place {}, the village is there instead", name, e);
            problem = "That place can't be loaded";
            return Village.build();
        }
    }

    private static Read read(String name) {
        Read read = new Read(name, load(name));
        known = new Read(name, read.place.small());
        return read;
    }

    private static void build(Read read) {
        long start = System.nanoTime();
        Place3d made = read.place;
        finish(new Built(read.name, made, Mesh3d.build(made, true), false));
        finish(new Built(read.name, made, Mesh3d.build(made, false), true));
        Lobby.LOG.info("Lobby: the place is ready after {} ms", (System.nanoTime() - start) / 1_000_000);
    }

    private static void finish(Built built) {
        Built old = DONE.getAndSet(built);
        if (old != null) {
            MemoryUtil.memFree(old.corners);
        }
    }

    /** So that the ground is where the players of the lobby stand. scale: pixels for a block. floor and h: also in pixels. */
    static View aim(double scale, double floor, double w, double h, double mx) {
        double far = h / (2 * SLOPE * scale);
        double below = (floor / h * 2 - 1) * SLOPE;
        way = far * (Math.cos(DOWN) - below * Math.sin(DOWN));
        height = far * (Math.sin(DOWN) + below * Math.cos(DOWN));
        lookX += (Math.clamp(mx / w * 2 - 1, -1, 1) - lookX) * 0.04;
        fly = Enter.way();
        wide = FOV;
        if (fly == 0) {
            return new View(scale, floor, way);
        }
        way *= 1 - fly;
        height += (Enter.EYES - height) * fly;
        wide = (float) (FOV + (Minecraft.getInstance().options.fov().get() - FOV) * fly);
        double down = DOWN * (1 - fly);
        double deep = Math.max(0.2, way * Math.cos(down) + height * Math.sin(down));
        double focus = h / 2 / Math.tan(Math.toRadians(wide / 2));
        return new View(focus / deep, h / 2 - (way * Math.sin(down) - height * Math.cos(down)) / deep * focus, way);
    }

    /** Instead of the picture behind menus. Returns false if that should be drawn. */
    public static boolean draw() {
        Minecraft mc = Minecraft.getInstance();
        if (mc.level != null && !Enter.on() || !on()) {
            return false;
        }
        try {
            Built built = DONE.getAndSet(null);
            if (built != null) {
                try {
                    SceneGl.upload(built.corners);
                } finally {
                    MemoryUtil.memFree(built.corners);
                }
                there = built.name;
                place = built.place.small(); // the blocks are not needed any more
                if (built.last) {
                    if (TEST) {
                        Lobby.LOG.info("Lobby: place with {} faces", built.corners.limit() / Mesh3d.CORNER / 4);
                    }
                }
            }
            if (place == null) {
                return false;
            }
            double time = System.nanoTime() / 1e9;
            double turn = Math.toRadians(place.yaw + orbit + (still ? 0 : 2.6 * Math.sin(time / 9) + 2 * lookX) * (1 - fly));
            Matrix4f view = new Matrix4f().rotateX((float) (DOWN * (1 - fly))).rotateY((float) (turn + Math.PI))
                    .translate((float) -(place.x + Math.sin(turn) * way), (float) -(place.y + height), (float) -(place.z - Math.cos(turn) * way));
            SceneGl.draw(mc, view, wide);
            return true;
        } catch (ReflectiveOperationException | RuntimeException e) {
            broken = true;
            Lobby.LOG.warn("Lobby: can't draw the place, probably because of another mod. The game's picture is back", e);
            return false;
        }
    }
}
