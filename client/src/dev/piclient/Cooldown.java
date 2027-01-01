package dev.piclient;

import net.minecraft.client.Minecraft;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Draws less while the processor is too hot or the computer runs out of memory, and everything again afterwards. Your own
 * settings are never touched, so nothing stays changed if the game ends meanwhile.
 */
public final class Cooldown {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    private static final int PATIENCE = TEST ? 3 : 10; // seconds
    private static final int CALM = TEST ? 5 : 60;
    private static final int COOL = 72; // degrees. Well below where it starts, or it would go back and forth
    private static final int SWAPS = 20; // MB per second
    private static final int STEPS = 3;
    private static int step;
    private static int bad;
    private static int good;
    private static int ticks;

    private Cooldown() {}

    static boolean noBloom() {
        return step > 0;
    }

    /** How far to draw, when you want this far. */
    public static int distance(int chunks) {
        return step < 2 ? chunks : Math.min(chunks, Math.max(4, step == 2 ? chunks * 2 / 3 : chunks / 2));
    }

    static void tick(Minecraft mc) {
        if (!Feature.COOL_DOWN.on()) {
            step = bad = good = 0;
            return;
        }
        if (mc.level == null || ++ticks % 20 != 0 || Tuner.busy() || Benchmark.running()) {
            return;
        }
        Monitor.Health now = Monitor.health();
        boolean swaps = now.swapMb() >= SWAPS;
        boolean trouble = now.tooHot() || swaps;
        bad = trouble ? bad + 1 : 0;
        good = !swaps && now.celsius() < COOL ? good + 1 : 0;
        if (bad >= PATIENCE && step < STEPS) {
            step += step == 0 && !Feature.BLOOM.on() ? 2 : 1;
            bad = -PATIENCE; // what it changed needs time to help
            tell((swaps ? "Memory is full" : now.celsius() + " degrees") + ": drawing less until it is better");
        } else if (good >= CALM && step > 0) {
            step--;
            good = 0;
            if (step == 1 && !Feature.BLOOM.on()) {
                step = 0;
            }
            if (step == 0) {
                tell("Cooled down: everything is drawn again");
            }
        }
    }

    private static void tell(String text) {
        PiClient.flash(text, 4);
        if (TEST) {
            LOG.info("Cooldown: step {}, draws {} chunks, {}", step, Minecraft.getInstance().options.getEffectiveRenderDistance(), text);
        }
    }
}
