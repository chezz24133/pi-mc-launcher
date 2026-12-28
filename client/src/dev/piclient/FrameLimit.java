package dev.piclient;

import net.minecraft.client.Minecraft;

/** Takes the frame limit and VSync away while something is measured. With them on, every setting looks equally fast. */
public final class FrameLimit {
    private static boolean lifted;
    private static boolean vsync;

    private FrameLimit() {}

    public static boolean lifted() {
        return lifted;
    }

    static void lift(Minecraft mc) {
        if (!lifted) {
            lifted = true;
            vsync = mc.options.enableVsync().get();
            if (vsync) {
                mc.options.enableVsync().set(false);
            }
        }
    }

    static void restore(Minecraft mc) {
        if (lifted) {
            lifted = false;
            if (vsync) {
                mc.options.enableVsync().set(true);
            }
        }
    }
}
