package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.util.ArrayDeque;
import net.minecraft.client.Minecraft;

/** Keys, zoom and the other things that run while you play. */
public final class PiClient {
    private static final float ZOOM = 4f;
    private static final ArrayDeque<Long> LEFT = new ArrayDeque<>();
    private static final ArrayDeque<Long> RIGHT = new ArrayDeque<>();
    private static boolean sprinting;
    private static float zoom = 1f;
    private static long zoomTime;

    private PiClient() {}

    public static void tick(Minecraft mc) {
        boolean playing = mc.player != null && mc.gui.screen() == null;
        // Vanilla's own "sprint: toggle" option flips on every press, so leave that one alone
        boolean sprint = Feature.SPRINT.on() && playing && !mc.options.toggleSprint().get();
        if (sprint) {
            mc.options.keySprint.setDown(true);
        } else if (sprinting && !mc.options.toggleSprint().get()) {
            mc.options.keySprint.setDown(false);
        }
        sprinting = sprint;
        Hud.tick(mc);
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
            return mc.gui.screen() instanceof MenuScreen;
        }
        if (mc.gui.screen() != null) {
            return false;
        }
        mc.gui.setScreen(new MenuScreen());
        return true;
    }

    public static boolean isDown(int key) {
        return key > 0 && InputConstants.isKeyDown(key);
    }

    /** Smoothly narrows the field of view while the zoom key is held. */
    public static float zoomed(float fov) {
        Minecraft mc = Minecraft.getInstance();
        boolean active = Feature.ZOOM.on() && mc.player != null && mc.gui.screen() == null && isDown(Settings.zoomKey);
        long now = System.nanoTime();
        float step = Math.min(1f, (now - zoomTime) / 80_000_000f);
        zoomTime = now;
        zoom += ((active ? ZOOM : 1f) - zoom) * step;
        if (!active && zoom < 1.01f) {
            zoom = 1f;
        }
        return fov / zoom;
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
