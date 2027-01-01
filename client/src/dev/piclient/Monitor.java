package dev.piclient;

import com.sun.management.OperatingSystemMXBean;
import com.sun.management.ThreadMXBean;
import java.io.IOException;
import java.lang.management.GarbageCollectorMXBean;
import java.lang.management.ManagementFactory;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.client.Minecraft;

/**
 * Measures how the game runs. The render thread only notes when each frame starts; a quiet background thread reads the
 * rest once a second. What a computer can't tell is -1.
 */
public final class Monitor {
    private static final int FRAMES = 1 << 15;
    private static final long[] TIMES = new long[FRAMES];
    /** Smaller Java downloads may leave this out, and Minecraft itself runs without it. */
    private static final boolean DETAILS = ModuleLayer.boot().findModule("jdk.management").isPresent();
    private static final Path THERMAL = Path.of(System.getProperty("piclient.thermal", "/sys/class/thermal/thermal_zone0/temp")); // for the test
    private static final Path SWAPPED = Path.of("/proc/vmstat");
    private static final Path CPU = Path.of("/sys/devices/system/cpu/cpufreq/policy0");
    private static final Path GPU_FILES = Path.of("/proc/self/fdinfo");
    private static final Path LOW_VOLTAGE = lowVoltageFile();

    private static volatile long frames;
    private static volatile long renderThread = -1;
    private static long lastFrame;
    private static double startSeconds = -1;
    private static double worldSeconds = -1;
    private static long worldStart;
    private static Object world;
    private static List<Path> gpuFiles = List.of();
    private static long gpuFilesRead;
    private static long swappedPages = -1;
    private static long pageSize;
    private static volatile Stats latest;
    private static volatile Health health = new Health(-1, false, false, 0, -1, 0);

    /** Everything that only ever counts up. The difference between two of these describes the time between them. */
    public record Counters(long nanos, long frames, long gcMillis, long allocated, long cpuNanos, long renderNanos, long gpuNanos) {}

    /** cpu: 100 is one whole core. render and gpu: how busy the render thread and the graphics chip were, in percent. */
    public record Stats(
            double seconds, int frames, double fps, double low1, double low01, double frameMs, double worstMs,
            double cpu, double render, double gpu, double allocatedMbPerSecond, double gcMsPerSecond, long heapMb) {}

    /**
     * slowed: the processor runs below its full speed because it is too hot. others: how busy other programs keep the
     * whole processor, in percent. swapMb: how much was read back from the swap file in the last second.
     */
    public record Health(int celsius, boolean slowed, boolean lowPower, int others, int mhz, int swapMb) {
        /** Processors of PCs are made for more than the one of the Pi. */
        boolean tooHot() {
            return LOW_VOLTAGE == null ? celsius >= 92 : slowed || celsius >= 82;
        }
    }

    /** Only touched when DETAILS is true, so that a Java without these classes never looks for them. */
    private static final class Details {
        static final ThreadMXBean THREADS = (ThreadMXBean) ManagementFactory.getThreadMXBean();
        static final OperatingSystemMXBean SYSTEM = (OperatingSystemMXBean) ManagementFactory.getOperatingSystemMXBean();
    }

    private Monitor() {}

    /** Runs at the start of each frame on the render thread. */
    public static void frame() {
        long now = System.nanoTime();
        if (lastFrame != 0) {
            TIMES[(int) (frames & FRAMES - 1)] = now - lastFrame;
            frames++; // only this thread writes it
            Stutter.frame(now - lastFrame);
        } else {
            renderThread = Thread.currentThread().threadId();
            Stutter.begin();
            Thread thread = new Thread(Monitor::watch, "Pi Client monitor");
            thread.setDaemon(true);
            thread.setPriority(Thread.MIN_PRIORITY);
            thread.start();
        }
        lastFrame = now;
        Benchmark.frame();
        Tuner.frame();
    }

    /** Notes how long the game took to start and the world to appear. */
    static void tick(Minecraft mc) {
        if (startSeconds < 0 && Compat.screen(mc) != null) {
            startSeconds = (System.currentTimeMillis() - ManagementFactory.getRuntimeMXBean().getStartTime()) / 1000.0;
        }
        if (mc.level != world) {
            world = mc.level;
            worldStart = world == null ? 0 : System.nanoTime();
        }
        double seconds = (System.nanoTime() - worldStart) / 1e9;
        if (worldStart != 0 && Compat.screen(mc) == null && seconds > 1 && mc.levelRenderer.hasRenderedAllSections()) {
            worldStart = 0;
            worldSeconds = seconds;
        }
    }

    /** How long one of the last frames took, in milliseconds. 0 is the newest. */
    static float frameMs(int back) {
        long frame = frames - 1 - back;
        return frame < 0 ? 0 : TIMES[(int) (frame & FRAMES - 1)] / 1e6f;
    }

    static double startSeconds() {
        return startSeconds;
    }

    static double worldSeconds() {
        return worldSeconds;
    }

    /** The last second or so, or null right after the start. */
    public static Stats latest() {
        return latest;
    }

    public static Health health() {
        return health;
    }

    private static void watch() {
        Counters before = count();
        while (true) {
            try {
                Thread.sleep(1000);
            } catch (InterruptedException e) {
                return;
            }
            Counters now = count();
            latest = between(before, now);
            health = readHealth();
            Stutter.watch(now.gcMillis - before.gcMillis);
            before = now;
        }
    }

    static long frames() {
        return frames;
    }

    /** The length of the typical frame since then, in milliseconds. */
    static double median(long sinceFrame) {
        int count = (int) Math.min(frames - sinceFrame, FRAMES - 1);
        long[] times = new long[count];
        for (int i = 0; i < count; i++) {
            times[i] = TIMES[(int) (frames - 1 - i & FRAMES - 1)];
        }
        Arrays.sort(times);
        return count == 0 ? 0 : (times[count / 2] + times[(count - 1) / 2]) / 2e6;
    }

    public static synchronized Counters count() {
        long gc = 0;
        for (GarbageCollectorMXBean bean : ManagementFactory.getGarbageCollectorMXBeans()) {
            String name = bean.getName();
            if (!name.contains("Cycles") && !name.contains("Concurrent")) { // those run beside the game
                gc += Math.max(0, bean.getCollectionTime());
            }
        }
        return new Counters(System.nanoTime(), frames, gc, DETAILS ? Details.THREADS.getTotalThreadAllocatedBytes() : -1,
                DETAILS ? Details.SYSTEM.getProcessCpuTime() : -1,
                renderThread < 0 ? -1 : ManagementFactory.getThreadMXBean().getThreadCpuTime(renderThread), gpuNanos());
    }

    public static Stats between(Counters a, Counters b) {
        double nanos = Math.max(1, b.nanos - a.nanos);
        int count = (int) Math.min(b.frames - a.frames, FRAMES - 1);
        long[] times = new long[count];
        for (int i = 0; i < count; i++) {
            times[i] = TIMES[(int) (b.frames - 1 - i & FRAMES - 1)];
        }
        Arrays.sort(times);
        double average = Arrays.stream(times).average().orElse(nanos);
        Runtime rt = Runtime.getRuntime();
        return new Stats(nanos / 1e9, count, 1e9 / average, 1e9 / slowest(times, 100, average), 1e9 / slowest(times, 1000, average),
                average / 1e6, count == 0 ? average / 1e6 : times[count - 1] / 1e6,
                percent(a.cpuNanos, b.cpuNanos, nanos), percent(a.renderNanos, b.renderNanos, nanos),
                percent(a.gpuNanos, b.gpuNanos, nanos),
                a.allocated < 0 ? -1 : (b.allocated - a.allocated) / 1048576.0 / (nanos / 1e9),
                (b.gcMillis - a.gcMillis) / (nanos / 1e9), rt.totalMemory() - rt.freeMemory() >> 20);
    }

    /** The average of the slowest hundredth (or thousandth) of the frames, in nanoseconds. */
    private static double slowest(long[] sorted, int part, double otherwise) {
        int take = Math.max(1, sorted.length / part);
        return Arrays.stream(sorted, Math.max(0, sorted.length - take), sorted.length).average().orElse(otherwise);
    }

    private static double percent(long from, long to, double nanos) {
        return from < 0 || to < 0 ? -1 : Math.max(0, (to - from) * 100 / nanos);
    }

    /** Linux's open source graphics drivers count the time the chip works for each program. */
    private static long gpuNanos() {
        long now = System.nanoTime();
        if (gpuFilesRead == 0 || now - gpuFilesRead > 30_000_000_000L) {
            gpuFilesRead = now;
            gpuFiles = findGpuFiles();
        }
        Map<String, Long> clients = new HashMap<>(); // one client can have several open files
        for (Path file : gpuFiles) {
            String client = "";
            long busy = -1;
            for (String line : lines(file)) {
                if (line.startsWith("drm-client-id:")) {
                    client = line;
                } else if (line.startsWith("drm-engine-render:") || line.startsWith("drm-engine-gfx:")) {
                    busy = number(line);
                }
            }
            if (busy >= 0) {
                clients.merge(client, busy, Math::max);
            }
        }
        return clients.isEmpty() ? -1 : clients.values().stream().mapToLong(Long::longValue).sum();
    }

    private static List<Path> findGpuFiles() {
        List<Path> found = new ArrayList<>();
        if (Files.isDirectory(GPU_FILES)) {
            try (DirectoryStream<Path> files = Files.newDirectoryStream(GPU_FILES)) {
                for (Path file : files) {
                    if (lines(file).stream().anyMatch(line -> line.startsWith("drm-engine-"))) {
                        found.add(file);
                    }
                }
            } catch (IOException | RuntimeException e) {
                return List.of();
            }
        }
        return found;
    }

    private static Health readHealth() {
        long temperature = number(first(THERMAL));
        long most = number(first(CPU.resolve("cpuinfo_max_freq")));
        long allowed = number(first(CPU.resolve("scaling_max_freq")));
        long now = number(first(CPU.resolve("scaling_cur_freq")));
        double own = latest == null ? 0 : latest.cpu / Runtime.getRuntime().availableProcessors();
        double others = DETAILS ? Math.max(0, Details.SYSTEM.getCpuLoad() * 100 - own) : 0;
        boolean busy = latest != null && latest.cpu > 80;
        // The Pi's firmware lowers the clock from 80 degrees on
        boolean hot = temperature >= 80_000 && (allowed < most || busy && now < most * 0.95);
        return new Health(temperature < 0 ? -1 : (int) (temperature / 1000), hot, LOW_VOLTAGE != null && number(first(LOW_VOLTAGE)) == 1, (int) others,
                now < 0 ? -1 : (int) (now / 1000), swapped());
    }

    private static int swapped() {
        long pages = -1;
        for (String line : lines(SWAPPED)) {
            if (line.startsWith("pswpin ")) {
                pages = number(line);
            }
        }
        long before = swappedPages;
        swappedPages = pages;
        return before < 0 || pages < 0 ? 0 : (int) ((pages - before) * pageSize() >> 20);
    }

    /** 4 KB, or 16 KB on Raspberry Pi OS. */
    private static long pageSize() {
        if (pageSize == 0) {
            pageSize = 4096;
            try (var maps = Files.newBufferedReader(Path.of("/proc/self/smaps"))) {
                for (String line = maps.readLine(); line != null; line = maps.readLine()) {
                    if (line.startsWith("KernelPageSize:")) {
                        pageSize = number(line) * 1024;
                        break;
                    }
                }
            } catch (IOException | RuntimeException e) {
                // the usual one then
            }
        }
        return pageSize;
    }

    private static Path lowVoltageFile() {
        for (int i = 0; i < 10; i++) {
            Path sensor = Path.of("/sys/class/hwmon/hwmon" + i);
            if (first(sensor.resolve("name")).equals("rpi_volt")) {
                return sensor.resolve("in0_lcrit_alarm");
            }
        }
        return null;
    }

    static String first(Path file) {
        List<String> lines = lines(file);
        return lines.isEmpty() ? "" : lines.getFirst().trim();
    }

    static List<String> lines(Path file) {
        try {
            return Files.readAllLines(file);
        } catch (IOException | RuntimeException e) {
            return List.of(); // not this kind of computer, or the file is gone again
        }
    }

    /** The first whole number in the text, or -1. */
    private static long number(String text) {
        int start = 0;
        while (start < text.length() && !Character.isDigit(text.charAt(start))) {
            start++;
        }
        int end = start;
        while (end < text.length() && Character.isDigit(text.charAt(end))) {
            end++;
        }
        return start == end ? -1 : Long.parseLong(text, start, end, 10);
    }
}
