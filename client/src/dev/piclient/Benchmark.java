package dev.piclient;

import java.util.Locale;
import net.minecraft.client.Minecraft;
import net.minecraft.network.chat.Component;

/** Twenty seconds in one place, with one turn around in single player, so that two runs can be compared. */
public final class Benchmark {
    private static final double WARM_UP = 3;
    private static final double SECONDS = 20;
    private static long started;
    private static Monitor.Counters from;
    private static float yaw;
    private static double x;
    private static double z;
    private static int hottest;
    private static long mostHeap;
    private static boolean slowed;

    private Benchmark() {}

    static boolean running() {
        return started != 0;
    }

    static String status() {
        double left = WARM_UP + SECONDS - (System.nanoTime() - started) / 1e9;
        return String.format(Locale.ROOT, "Measuring, please stand still: %.0f", Math.max(0, left));
    }

    static void start(Minecraft mc) {
        Tuner.stop(mc);
        FrameLimit.lift(mc);
        started = System.nanoTime();
        from = null;
        yaw = mc.player.getYRot();
        x = mc.player.getX();
        z = mc.player.getZ();
        hottest = -1;
        mostHeap = 0;
        slowed = false;
    }

    static void stop(Minecraft mc) {
        if (running()) {
            started = 0;
            FrameLimit.restore(mc);
            if (mc.player != null) {
                mc.player.setYRot(yaw);
            }
        }
    }

    /** Turns the camera a little before each frame. On a server you just look ahead, turning might look like a cheat. */
    static void frame() {
        Minecraft mc = Minecraft.getInstance();
        if (from != null && running() && mc.player != null && mc.isLocalServer()) {
            double share = (System.nanoTime() - from.nanos()) / 1e9 / SECONDS;
            mc.player.setYRot(yaw + (float) (360 * share));
        }
    }

    static void tick(Minecraft mc) {
        if (!running()) {
            return;
        }
        if (mc.player == null || Compat.screen(mc) != null || !mc.isWindowActive()
                || Math.hypot(mc.player.getX() - x, mc.player.getZ() - z) > 2) {
            stop(mc);
            if (mc.player != null) {
                Compat.showMessage(mc, Component.literal("Pi Client: the benchmark was stopped"));
            }
            return;
        }
        double seconds = (System.nanoTime() - started) / 1e9;
        if (from == null) {
            if (seconds >= WARM_UP) {
                from = Monitor.count();
            }
            return;
        }
        Monitor.Stats now = Monitor.latest();
        hottest = Math.max(hottest, Monitor.health().celsius());
        slowed |= Monitor.health().slowed();
        mostHeap = Math.max(mostHeap, now == null ? 0 : now.heapMb());
        if (seconds < WARM_UP + SECONDS) {
            return;
        }
        Monitor.Stats stats = Monitor.between(from, Monitor.count());
        stop(mc);
        History.Run run = new History.Run(stats, mostHeap, hottest, slowed, Report.setup(mc), Report.place(mc));
        History.Run last = History.lastRunLike(run);
        History.add(run);
        Report.write(mc);
        Compat.showMessage(mc, Component.literal("Pi Client: " + run.text() + (last == null ? "" : ". " + run.comparedTo(last))));
    }
}
