package dev.piclient;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import net.minecraft.client.Minecraft;

/**
 * Why the game stood still for a moment: memory that was moved out to the disk, other programs on the processor, or Java
 * cleaning up. Says so in the log, at most once a minute. The numbers are there on Linux; elsewhere only Java's own.
 */
final class Stutter {
    private static final long LONG = 100_000_000; // nanoseconds for one frame
    private static final long EVERY = 60_000_000_000L;

    private static volatile int late;
    private static volatile long worst;
    private static Path waits; // for the processor
    private static Path memory;
    private static long waitedBefore = -1;
    private static long stalledBefore = -1;
    private static int lateBefore;
    // Only of the seconds with a late frame
    private static long cleaning;
    private static long waited;
    private static long stalled;
    private static int frames;
    private static long toldAt = System.nanoTime();
    private static volatile String latest = "";

    private Stutter() {}

    /** On the thread that draws. */
    static void begin() {
        try {
            Path self = Path.of("/proc/thread-self").toRealPath();
            waits = self.resolve("schedstat");
            for (String line : Monitor.lines(self.resolve("cgroup"))) {
                if (line.startsWith("0::")) {
                    memory = Path.of("/sys/fs/cgroup" + line.substring(3), "memory.pressure");
                }
            }
            if (memory == null || !Files.isReadable(memory)) {
                memory = Path.of("/proc/pressure/memory");
            }
        } catch (IOException | RuntimeException e) {
            // not Linux
        }
    }

    static void frame(long nanos) {
        if (nanos > LONG) {
            late++; // only this thread writes it
            worst = Math.max(worst, nanos);
        }
    }

    /** What went wrong last, or "". */
    static String latest() {
        return latest;
    }

    /** Once a second, beside the game. */
    static void watch(long cleaned) {
        long wait = second(waits);
        long stall = total(memory);
        int now = late;
        Minecraft mc = Minecraft.getInstance();
        boolean counts = mc != null && Monitor.startSeconds() >= 0 && !Compat.loading(mc) && mc.isWindowActive();
        if (now != lateBefore && counts) {
            frames += now - lateBefore;
            cleaning += cleaned;
            waited += waitedBefore < 0 ? 0 : (wait - waitedBefore) / 1_000_000;
            stalled += stalledBefore < 0 ? 0 : (stall - stalledBefore) / 1000;
        }
        if (!counts) {
            worst = 0;
        }
        lateBefore = now;
        waitedBefore = wait;
        stalledBefore = stall;
        if (System.nanoTime() - toldAt < EVERY) {
            return;
        }
        toldAt = System.nanoTime();
        if (frames > 0) {
            latest = String.format(Locale.ROOT, "%d frames took over 100 ms in the last minute, the longest %d ms. In those seconds the game waited %d ms for memory"
                    + " and %d ms for the processor, and Java cleaned up for %d ms", frames, worst / 1_000_000, stalled, waited, cleaning);
            Lobby.LOG.info("Stutter: {}", latest);
        }
        frames = 0;
        cleaning = waited = stalled = worst = 0;
    }

    /** The second number of the file: how long the thread was ready but had no processor, in nanoseconds. */
    private static long second(Path file) {
        String[] parts = file == null ? new String[0] : Monitor.first(file).split(" ");
        return parts.length < 2 ? -1 : Long.parseLong(parts[1]);
    }

    /** "full avg10=0.00 avg60=0.00 avg300=0.00 total=123": how long everything stood still, in microseconds. */
    private static long total(Path file) {
        if (file != null) {
            for (String line : Monitor.lines(file)) {
                int at = line.indexOf("total=");
                if (line.startsWith("full") && at > 0) {
                    return Long.parseLong(line.substring(at + 6).trim());
                }
            }
        }
        return -1;
    }
}
