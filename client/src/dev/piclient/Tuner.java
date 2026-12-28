package dev.piclient;

import java.util.ArrayDeque;
import java.util.Deque;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Random;
import net.minecraft.client.Minecraft;
import net.minecraft.network.chat.Component;

/**
 * Pi Intelligence: finds out what makes the game faster on this computer and in this place. Nothing is assumed. Each
 * change is switched on and off a few times while the frames are timed, and only stays if it clearly helped.
 */
public final class Tuner {
    public enum Mode {
        MANUAL("By hand", "Changes nothing until you ask for it"),
        SUGGEST("Suggest", "Tells you what to try when the game is slower than your goal"),
        AUTOMATIC("Automatic", "Tests changes while you play below your goal. Things may flicker for some seconds");

        final String title;
        final String about;

        Mode(String title, String about) {
            this.title = title;
            this.about = about;
        }
    }

    static final int[] GOALS = {20, 30, 40, 60};
    private static final double LEAST_GAIN = 0.05;
    /**
     * The change is off in one half of each pair and on in the other. Which comes first and how long it lasts is up to
     * chance. In a fixed order, anything else that comes and goes every few seconds would look like a gain or a loss.
     */
    private static final int PAIRS = 15;
    /** While it stays unclear, this many rounds of pairs. */
    private static final int ROUNDS = 4;
    private static final boolean[] ON_FIRST = new boolean[PAIRS * ROUNDS];
    /** A gain this many standard errors from zero is luck about once in a hundred times. */
    private static final double SURE = 2.5;
    /** Frames that were already on their way when something changed. */
    private static final int SETTLE = 4;
    /** Seconds. Short, so that whatever else goes on is the same in both halves of a pair. */
    private static final double MEASURE = 0.2;
    private static final long RETRY = 10 * 60_000_000_000L;

    private static final Deque<Tweak> QUEUE = new ArrayDeque<>();
    private static final Map<String, Long> TRIED = new HashMap<>();
    private static boolean finding;
    private static int kept;

    // RandomGenerator.getDefault() needs a module that smaller Java downloads leave out
    private static final Random RANDOM = new Random();
    private static double length;
    private static Tweak trial;
    private static int before;
    private static int faster;
    private static int turn;
    private static long turnStart;
    private static long turnFrame;
    private static long from;
    private static final double[] MS = new double[2 * PAIRS * ROUNDS];

    private static long worldSince;
    private static Object world;
    private static Monitor.Counters window;
    private static int slowWindows;
    private static int fastWindows;
    private static String hint = "";
    private static long hintUntil;
    private static long nextHint;

    private Tuner() {}

    static boolean busy() {
        return finding || trial != null;
    }

    /** What to show on the screen right now, or "". */
    static String status() {
        if (trial != null) {
            return "Testing: " + trial.title + (finding ? " (" + (QUEUE.size() + 1) + " left)" : "");
        }
        return System.nanoTime() < hintUntil ? hint : "";
    }

    /** Tests everything that could help, until the goal is reached. */
    static void findBest(Minecraft mc) {
        stop(mc);
        Benchmark.stop(mc);
        QUEUE.clear();
        for (Tweak tweak : Tweak.ALL) {
            if (tweak.useful()) {
                QUEUE.add(tweak);
            }
        }
        if (QUEUE.isEmpty()) {
            Compat.showMessage(mc, Component.literal("Pi Client: there is nothing left to try"));
            return;
        }
        finding = true;
        kept = 0;
        FrameLimit.lift(mc);
        next(mc);
    }

    static void undoAll(Minecraft mc) {
        stop(mc);
        for (String key : List.copyOf(Settings.TUNED.keySet())) {
            undo(key);
        }
        Settings.save();
    }

    private static void undo(String key) {
        Integer value = Settings.TUNED.remove(key);
        Tweak tweak = Tweak.byKey(key);
        if (value != null && tweak != null) {
            tweak.set(value);
        }
    }

    /** Leaves everything the way it was before the test that is running. */
    static void stop(Minecraft mc) {
        if (trial != null) {
            trial.set(before);
            trial = null;
        }
        if (finding) {
            finding = false;
            QUEUE.clear();
            FrameLimit.restore(mc);
        }
    }

    static void tick(Minecraft mc) {
        long now = System.nanoTime();
        if (mc.level != world) {
            stop(mc);
            world = mc.level;
            worldSince = now;
            window = null;
        }
        boolean playing = mc.player != null && Compat.screen(mc) == null && mc.isWindowActive();
        if (!playing) {
            if (busy()) {
                stop(mc);
            }
            window = null;
            return;
        }
        if (trial == null && Settings.mode != Mode.MANUAL && !Benchmark.running() && now - worldSince > 30_000_000_000L) {
            watch(mc, now);
        }
    }

    private static void next(Minecraft mc) {
        while (!QUEUE.isEmpty()) {
            Tweak tweak = QUEUE.poll();
            if (tweak.useful()) {
                start(tweak);
                return;
            }
        }
        finding = false;
        FrameLimit.restore(mc);
        Settings.save();
        Report.write(mc);
        Compat.showMessage(mc, Component.literal(kept == 0
                ? "Pi Client: nothing I tried made a clear difference here"
                : "Pi Client: done, kept " + kept + (kept == 1 ? " change" : " changes") + ". See the Tune tab"));
    }

    private static void start(Tweak tweak) {
        trial = tweak;
        before = tweak.value();
        faster = tweak.faster();
        turn = 0;
        turnStart = System.nanoTime();
        turnFrame = Monitor.frames();
        from = -1;
        for (int i = 0; i < ON_FIRST.length; i++) {
            ON_FIRST[i] = !tweak.slow && RANDOM.nextBoolean();
        }
        length = MEASURE;
        tweak.set(isOn() ? faster : before);
        TRIED.put(tweak.key, turnStart);
    }

    /** Runs at the start of each frame. */
    static void frame() {
        if (trial == null) {
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        long now = System.nanoTime();
        double seconds = (now - turnStart) / 1e9;
        if (from < 0) {
            // After a change of the render distance the world is built again. That must not count
            boolean settled = trial.slow && turn > 0
                    ? seconds > 2 && mc.levelRenderer.hasRenderedAllSections() || seconds > 20
                    : Monitor.frames() - turnFrame >= SETTLE;
            if (settled) {
                from = Monitor.frames();
                turnStart = now;
            }
            return;
        }
        if (seconds < (trial.slow ? 4 : length) || Monitor.frames() - from < 4) {
            return;
        }
        MS[turn++] = Monitor.median(from); // one long hitch must not decide
        from = -1;
        turnStart = now;
        turnFrame = Monitor.frames();
        length = MEASURE + RANDOM.nextDouble() * MEASURE;
        if (turn == (trial.slow ? 2 : MS.length) || !trial.slow && turn % (2 * PAIRS) == 0 && isClear()) {
            finish(mc);
        } else {
            trial.set(isOn() ? faster : before);
        }
    }

    private static boolean isOn() {
        return turn % 2 == 0 == ON_FIRST[turn / 2];
    }

    /** How much shorter the frames got, and how far off that may be. */
    private record Gain(double before, double after, double share, double error) {
        boolean helped() {
            // Only measured once each way, so it takes a bigger difference to be believed
            return error == 0 ? share > 0.08 : share >= LEAST_GAIN && share > error;
        }
    }

    private static Gain gain() {
        int pairs = turn / 2;
        double before = 0;
        double after = 0;
        double[] shares = new double[pairs];
        double share = 0;
        for (int i = 0; i < pairs; i++) {
            int first = ON_FIRST[i] ? 1 : 0;
            double a = MS[2 * i + first];
            double b = MS[2 * i + 1 - first];
            before += a / pairs;
            after += b / pairs;
            shares[i] = (a - b) / a;
            share += shares[i] / pairs;
        }
        double spread = 0;
        for (double s : shares) {
            spread += (s - share) * (s - share);
        }
        return new Gain(before, after, share, pairs == 1 ? 0 : SURE * Math.sqrt(spread / (pairs - 1) / pairs));
    }

    private static boolean isClear() {
        Gain gain = gain();
        return gain.helped() || gain.share + gain.error < LEAST_GAIN;
    }

    private static void finish(Minecraft mc) {
        Gain gain = gain();
        boolean helped = gain.helped();
        Tweak tweak = trial;
        trial = null;
        tweak.set(helped ? faster : before);
        if (helped) {
            kept++;
            Settings.TUNED.putIfAbsent(tweak.key, before);
        }
        History.changed(tweak.title, 1000 / gain.before, 1000 / gain.after, gain.error, helped);
        if (finding) {
            if (helped && 1000 / gain.after >= Settings.goal * 1.05) {
                QUEUE.clear();
            }
            next(mc);
        } else {
            window = null;
            Settings.save();
        }
    }

    /** Looks at every five seconds of play. */
    private static void watch(Minecraft mc, long now) {
        if (window == null) {
            window = Monitor.count();
            return;
        }
        if (now - window.nanos() < 5_000_000_000L) {
            return;
        }
        Monitor.Counters count = Monitor.count();
        Monitor.Stats stats = Monitor.between(window, count);
        window = count;
        slowWindows = stats.fps() < Settings.goal * 0.9 && limit(mc, stats) != Limit.SETTING ? slowWindows + 1 : 0;
        fastWindows = stats.fps() > Settings.goal * 1.5 ? fastWindows + 1 : 0;
        if (slowWindows >= 2) {
            slowWindows = 0;
            Tweak tweak = suggestion(mc, stats, true);
            if (tweak == null) {
                return;
            }
            if (Settings.mode == Mode.AUTOMATIC) {
                start(tweak);
            } else if (now > nextHint) {
                hint = String.format(Locale.ROOT, "%.0f FPS. To get more, try: %s", stats.fps(), tweak.title);
                hintUntil = now + 8_000_000_000L;
                nextHint = now + 5 * 60_000_000_000L;
            }
        } else if (fastWindows >= 12 && Settings.mode == Mode.AUTOMATIC && !Settings.TUNED.isEmpty()) {
            fastWindows = 0; // plenty of room for a minute: give back what was changed last
            String key = List.copyOf(Settings.TUNED.keySet()).getLast();
            Tweak tweak = Tweak.byKey(key);
            undo(key);
            TRIED.put(key, now);
            Settings.save();
            if (tweak != null) {
                History.undone(tweak.title, stats.fps());
            }
        }
    }

    /** The next thing worth trying, or null. */
    static Tweak suggestion(Minecraft mc, Monitor.Stats stats, boolean onlyNew) {
        boolean graphics = limit(mc, stats) != Limit.PROCESSOR;
        long now = System.nanoTime();
        Tweak other = null;
        for (Tweak tweak : Tweak.ALL) {
            Long tried = TRIED.get(tweak.key);
            if (!tweak.useful() || onlyNew && tried != null && now - tried < RETRY) {
                continue;
            }
            if (tweak.graphics == graphics) {
                return tweak;
            }
            other = other == null ? tweak : other;
        }
        return other;
    }

    enum Limit {
        GRAPHICS("The graphics chip is the limit"),
        PROCESSOR("The game's main thread is the limit"),
        SETTING("Your frame limit or VSync is the limit"),
        OTHERS("Other programs keep the processor busy"),
        UNCLEAR("Nothing is clearly the limit");

        final String text;

        Limit(String text) {
            this.text = text;
        }
    }

    static Limit limit(Minecraft mc, Monitor.Stats stats) {
        int most = mc.getFramerateLimitTracker().getFramerateLimit();
        if (mc.options.enableVsync().get()) {
            most = Math.min(most, Compat.refreshRate(mc));
        }
        if (!FrameLimit.lifted() && most > 0 && stats.fps() >= most * 0.93) {
            return Limit.SETTING;
        }
        if (stats.render() >= 70) {
            return Limit.PROCESSOR;
        }
        if (stats.gpu() >= 50) {
            return Limit.GRAPHICS;
        }
        return Monitor.health().others() > 50 ? Limit.OTHERS : Limit.UNCLEAR;
    }
}
