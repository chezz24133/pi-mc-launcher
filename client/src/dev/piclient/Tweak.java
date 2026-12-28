package dev.piclient;

import java.util.List;
import java.util.function.BooleanSupplier;
import java.util.function.IntConsumer;
import java.util.function.IntSupplier;
import net.minecraft.client.CloudStatus;
import net.minecraft.client.Minecraft;

/** One thing the tuner can change to make the game faster: a setting, and the value that costs less. */
final class Tweak {
    /** What each helps, and in the order to try them: the ones you notice least come first. */
    static final List<Tweak> ALL = List.of(
            feature(Feature.BLOOM, false, true, () -> true),
            feature(Feature.NO_SHADOWS, true, false, () -> options().entityShadows().get()),
            feature(Feature.NEAR_BLOCKS, true, false, () -> true),
            feature(Feature.NEAR_ENTITIES, true, false, () -> true),
            feature(Feature.STILL_TEXTURES, true, true, () -> true),
            feature(Feature.NO_CLOUDS, true, true, () -> options().cloudStatus().get() != CloudStatus.OFF),
            new Tweak("RESOLUTION_75", "3D resolution 75%", true, false, () -> Settings.resolution,
                    v -> Settings.resolution = v, () -> Settings.resolution > 75 && Compat.canScale(), () -> 75),
            feature(Feature.NO_PARTICLES, true, false, () -> true),
            feature(Feature.NO_WEATHER, true, true, () -> Minecraft.getInstance().level.getRainLevel(1) > 0),
            new Tweak("RESOLUTION_50", "3D resolution 50%", true, false, () -> Settings.resolution,
                    v -> Settings.resolution = v, () -> Settings.resolution > 50 && Compat.canScale(), () -> 50),
            new Tweak("DISTANCE", "Shorter render distance", false, true, () -> options().renderDistance().get(),
                    v -> options().renderDistance().set(v), () -> options().renderDistance().get() > 4,
                    () -> Math.max(4, options().renderDistance().get() * 2 / 3)));

    final String key;
    final String title;
    /** Helps the graphics chip. The others help the processor. */
    final boolean graphics;
    /** The world has to be built again after a change, so it can't be switched back and forth quickly. */
    final boolean slow;
    private final IntSupplier get;
    private final IntConsumer set;
    private final BooleanSupplier useful;
    private final IntSupplier faster;

    private Tweak(String key, String title, boolean graphics, boolean slow, IntSupplier get, IntConsumer set,
            BooleanSupplier useful, IntSupplier faster) {
        this.key = key;
        this.title = title;
        this.graphics = graphics;
        this.slow = slow;
        this.get = get;
        this.set = set;
        this.useful = useful;
        this.faster = faster;
    }

    private static Tweak feature(Feature f, boolean faster, boolean graphics, BooleanSupplier useful) {
        return new Tweak(f.name(), faster ? f.title : "No " + f.title.toLowerCase(), graphics, false, () -> f.on() ? 1 : 0,
                v -> f.set(v == 1), () -> f.on() != faster && useful.getAsBoolean(), () -> faster ? 1 : 0);
    }

    private static net.minecraft.client.Options options() {
        return Minecraft.getInstance().options;
    }

    static Tweak byKey(String key) {
        return ALL.stream().filter(t -> t.key.equals(key)).findFirst().orElse(null);
    }

    int value() {
        return get.getAsInt();
    }

    void set(int value) {
        if (value() != value) {
            set.accept(value);
        }
    }

    /** Whether there is anything left to gain here. */
    boolean useful() {
        return useful.getAsBoolean();
    }

    int faster() {
        return faster.getAsInt();
    }
}
