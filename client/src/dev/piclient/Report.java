package dev.piclient;

import java.io.IOException;
import java.lang.management.ManagementFactory;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Minecraft;
import org.slf4j.LoggerFactory;

/** pi-client-report.txt in the game folder: everything someone needs to help with a slow game. No names or addresses. */
final class Report {
    private static final Path FILE = FabricLoader.getInstance().getGameDir().resolve("pi-client-report.txt");

    private Report() {}

    /** Everything that changes how fast the game runs. */
    static String setup(Minecraft mc) {
        List<String> parts = new ArrayList<>();
        parts.add("Minecraft " + version("minecraft"));
        parts.add(mc.getWindow().getWidth() + "x" + mc.getWindow().getHeight());
        parts.add("3D resolution " + Settings.resolution + "%");
        parts.add("render distance " + mc.options.getEffectiveRenderDistance());
        parts.add("simulation distance " + mc.options.simulationDistance().get());
        parts.add("clouds " + mc.options.cloudStatus().get());
        parts.add("particles " + mc.options.particles().get());
        for (Feature f : Feature.values()) {
            if (f.on() && (f.tab == Feature.Tab.PERFORMANCE || f == Feature.BLOOM)) {
                parts.add(f.title.toLowerCase(Locale.ROOT));
            }
        }
        parts.add(FabricLoader.getInstance().getAllMods().size() + " mods and libraries");
        return String.join(", ", parts);
    }

    /** Tells places apart without saying where they are. */
    static String place(Minecraft mc) {
        String world = mc.isLocalServer() ? mc.getSingleplayerServer().getWorldData().getLevelName()
                : mc.getCurrentServer() == null ? "" : mc.getCurrentServer().ip;
        return Integer.toHexString((world + mc.level.dimension().identifier() + mc.player.getBlockX() / 8 + "," + mc.player.getBlockZ() / 8)
                .hashCode());
    }

    private static String version(String mod) {
        return FabricLoader.getInstance().getModContainer(mod).map(m -> m.getMetadata().getVersion().getFriendlyString()).orElse("?");
    }

    private static String or(double value, String unit) {
        return value < 0 ? "not known" : String.format(Locale.ROOT, "%.0f%s", value, unit);
    }

    static void write(Minecraft mc) {
        List<String> out = new ArrayList<>();
        out.add("Pi Client " + version("piclient") + " report");
        out.add("");
        out.add("Computer: " + computer());
        out.add("Processor cores: " + Runtime.getRuntime().availableProcessors());
        out.add("Graphics: " + Compat.graphics());
        out.add("System: " + System.getProperty("os.name") + " " + System.getProperty("os.version") + ", " + System.getProperty("os.arch"));
        out.add("Java: " + System.getProperty("java.vm.name") + " " + System.getProperty("java.version")
                + ", up to " + (Runtime.getRuntime().maxMemory() >> 20) + " MB, "
                + String.join(" + ", ManagementFactory.getGarbageCollectorMXBeans().stream().map(b -> b.getName()).toList()));
        Monitor.Health health = Monitor.health();
        out.add("Temperature: " + or(health.celsius(), " C") + (health.slowed() ? ", TOO HOT, running slower" : "")
                + (health.lowPower() ? ", POWER SUPPLY TOO WEAK" : ""));
        out.add("Starting the game: " + or(Monitor.startSeconds(), " s") + ", loading the last world: " + or(Monitor.worldSeconds(), " s"));
        out.add("Settings: " + setup(mc));
        if (!Stutter.latest().isEmpty()) {
            out.add("Last stutter: " + Stutter.latest());
        }
        out.add("");
        out.add("Benchmarks, newest first:");
        for (History.Run run : History.get().runs.reversed()) {
            out.add(String.format(Locale.ROOT, "  %s  %s, slowest 0.1%%: %.1f FPS, %.1f ms per frame", run.when(), run.text(), run.low01(), run.frameMs()));
            out.add(String.format(Locale.ROOT, "    processor %s (100%% is one core), main thread %s, graphics %s, memory %d MB, "
                    + "%s new, %.1f ms/s cleaning up, %d C%s", or(run.cpu(), "%"), or(run.render(), "%"), or(run.gpu(), "%"), run.mostHeapMb(),
                    or(run.allocatedMbPerSecond(), " MB/s"), run.gcMsPerSecond(), run.celsius(), run.slowed() ? " (too hot, slowed down)" : ""));
            out.add("    " + run.setup());
        }
        out.add("");
        out.add("Changes tested, newest first:");
        for (History.Change change : History.get().changes.reversed()) {
            out.add("  " + change.when() + "  " + change.text());
        }
        out.add("");
        out.add("Mods:");
        FabricLoader.getInstance().getAllMods().stream().filter(m -> m.getContainingMod().isEmpty())
                .map(m -> "  " + m.getMetadata().getId() + " " + m.getMetadata().getVersion().getFriendlyString()).sorted().forEach(out::add);
        Thread.ofVirtual().start(() -> {
            try {
                Files.write(FILE, out);
            } catch (IOException e) {
                LoggerFactory.getLogger("Pi Client").warn("Could not write {}", FILE, e);
            }
        });
    }

    private static String computer() {
        String model = Monitor.first(Path.of("/proc/device-tree/model")).replace("\0", "");
        return model.isEmpty() ? "not known" : model;
    }
}
