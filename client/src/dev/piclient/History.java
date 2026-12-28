package dev.piclient;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import net.fabricmc.loader.api.FabricLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** What was measured and changed so far, in config/pi-client-history.json. */
final class History {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();
    private static final Path FILE = FabricLoader.getInstance().getConfigDir().resolve("pi-client-history.json");
    private static final int MOST = 50;
    private static Data data;

    static final class Data {
        List<Run> runs = new ArrayList<>();
        List<Change> changes = new ArrayList<>();
    }

    /** One benchmark. setup: everything that has to be the same for a fair comparison. */
    record Run(String when, double fps, double low1, double low01, double frameMs, double cpu, double render, double gpu,
            double allocatedMbPerSecond, double gcMsPerSecond, long mostHeapMb, int celsius, boolean slowed, String setup, String place) {
        Run(Monitor.Stats s, long mostHeap, int celsius, boolean slowed, String setup, String place) {
            this(now(), s.fps(), s.low1(), s.low01(), s.frameMs(), s.cpu(), s.render(), s.gpu(), s.allocatedMbPerSecond(),
                    s.gcMsPerSecond(), mostHeap, celsius, slowed, setup, place);
        }

        String text() {
            return String.format(Locale.ROOT, "%.1f FPS, slowest 1%%: %.1f FPS", fps, low1);
        }

        String comparedTo(Run old) {
            double change = (fps / old.fps - 1) * 100;
            // The same settings measured twice were 5% apart on a Raspberry Pi 5
            String verdict = Math.abs(change) < 10 ? "about the same" : change < 0 ? "slower" : "faster";
            return String.format(Locale.ROOT, "Last time: %.1f (%+.0f%%, %s)", old.fps, change, verdict)
                    + (setup.equals(old.setup) ? "" : ". The settings changed in between");
        }
    }

    record Change(String when, String what, double fpsBefore, double fpsAfter, double sure, String result) {
        String text() {
            if (fpsBefore == fpsAfter) {
                return what + ": " + result;
            }
            return String.format(Locale.ROOT, "%s: %.0f to %.0f FPS, %s", what, fpsBefore, fpsAfter, result);
        }
    }

    private History() {}

    static synchronized Data get() {
        if (data == null) {
            try {
                data = Files.exists(FILE) ? GSON.fromJson(Files.readString(FILE), Data.class) : null;
            } catch (IOException | RuntimeException e) {
                LOG.warn("Could not read {}", FILE, e);
            }
            if (data == null || data.runs == null || data.changes == null) {
                data = new Data();
            }
        }
        return data;
    }

    static void changed(String what, double before, double after, double error, boolean kept) {
        add(get().changes, new Change(now(), what, before, after, error, kept ? "kept" : "no clear gain, undone"));
    }

    static void undone(String what, double fps) {
        add(get().changes, new Change(now(), what, fps, fps, 0, "not needed any more, undone"));
    }

    static void add(Run run) {
        add(get().runs, run);
    }

    private static <T> void add(List<T> list, T entry) {
        list.add(entry);
        while (list.size() > MOST) {
            list.removeFirst();
        }
        try {
            Files.createDirectories(FILE.getParent());
            Files.writeString(FILE, GSON.toJson(data));
        } catch (IOException e) {
            LOG.warn("Could not save {}", FILE, e);
        }
    }

    /** The last benchmark at the same place, or null. */
    static Run lastRunLike(Run run) {
        return get().runs.reversed().stream().filter(old -> run.place.equals(old.place)).findFirst().orElse(null);
    }

    private static String now() {
        return LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm"));
    }
}
