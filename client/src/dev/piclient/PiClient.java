package dev.piclient;

import java.util.ArrayDeque;
import net.minecraft.client.Minecraft;
import net.minecraft.network.chat.Component;

/** Keys, zoom and the other things that run while you play. */
public final class PiClient {
    private static final float ZOOM = 4f;
    private static final float MOST_ZOOM = 20f;
    private static final ArrayDeque<Long> LEFT = new ArrayDeque<>();
    private static final ArrayDeque<Long> RIGHT = new ArrayDeque<>();
    private static boolean sprinting;
    private static boolean dead;
    private static float zoom = 1f;
    private static float zoomGoal = ZOOM;
    private static long zoomTime;

    private PiClient() {}

    public static void tick(Minecraft mc) {
        boolean playing = mc.player != null && Compat.screen(mc) == null;
        // Vanilla's own "sprint: toggle" option flips on every press, so leave that one alone
        boolean sprint = Feature.SPRINT.on() && playing && !mc.options.toggleSprint().get();
        if (sprint) {
            mc.options.keySprint.setDown(true);
        } else if (sprinting && !mc.options.toggleSprint().get()) {
            mc.options.keySprint.setDown(false);
        }
        sprinting = sprint;
        Hud.tick(mc);
        Monitor.tick(mc);
        Benchmark.tick(mc);
        Tuner.tick(mc);
        Compat.setBloom(mc, Bloom.effect());
        boolean nowDead = mc.player != null && mc.player.isDeadOrDying();
        if (nowDead && !dead && Feature.DEATH_COORDS.on()) {
            Compat.showMessage(mc, Component.literal(String.format("You died at %d %d %d",
                    mc.player.getBlockX(), mc.player.getBlockY(), mc.player.getBlockZ())));
        }
        dead = nowDead;
    }

    /**
     * Opens the menu. Returns true if the key press was used up. This listens for the press itself: at a low frame
     * rate a quick tap is over before the next frame could look at the keyboard.
     */
    public static boolean menuKeyPressed(Minecraft mc, int key, boolean repeat) {
        if (key != Settings.menuKey || mc.player == null) {
            return false;
        }
        if (repeat) {
            return Compat.screen(mc) instanceof MenuScreen;
        }
        if (Compat.screen(mc) != null) {
            return false;
        }
        Compat.setScreen(mc, new MenuScreen());
        return true;
    }

    public static boolean isDown(int key) {
        return key > 0 && Compat.isKeyDown(Minecraft.getInstance(), key);
    }

    /** Smoothly narrows the field of view while the zoom key is held. */
    public static float zoomed(float fov) {
        Minecraft mc = Minecraft.getInstance();
        boolean active = zooming(mc);
        long now = System.nanoTime();
        float step = Math.min(1f, (now - zoomTime) / 80_000_000f);
        zoomTime = now;
        zoom += ((active ? zoomGoal : 1f) - zoom) * step;
        if (!active && zoom < 1.01f) {
            zoom = 1f;
            zoomGoal = ZOOM;
        }
        return fov / zoom;
    }

    private static boolean zooming(Minecraft mc) {
        return Feature.ZOOM.on() && mc.player != null && Compat.screen(mc) == null && isDown(Settings.zoomKey);
    }

    /** How much closer everything looks right now. The mouse gets slower by the same amount. */
    public static float zoom() {
        return zoom;
    }

    /** Scrolling while zoomed changes the zoom. Returns true if it did. */
    public static boolean scrolled(double amount) {
        if (amount == 0 || !zooming(Minecraft.getInstance())) {
            return false;
        }
        zoomGoal = Math.clamp(zoomGoal * (amount > 0 ? 1.25f : 0.8f), 1.5f, MOST_ZOOM);
        return true;
    }

    public static void clicked(boolean left) {
        (left ? LEFT : RIGHT).addLast(System.currentTimeMillis());
    }

    public static int clicksPerSecond(boolean left) {
        ArrayDeque<Long> clicks = left ? LEFT : RIGHT;
        long oldest = System.currentTimeMillis() - 1000;
        while (!clicks.isEmpty() && clicks.peekFirst() < oldest) {
            clicks.removeFirst();
        }
        return clicks.size();
    }

    /** Whether something this far from the camera should be left out. */
    public static boolean tooFar(Feature feature, double distanceSquared, double blocks) {
        return feature.on() && distanceSquared > blocks * blocks;
    }
}
