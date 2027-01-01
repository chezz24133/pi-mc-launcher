package dev.piclient;

import net.minecraft.client.Minecraft;
import org.slf4j.LoggerFactory;

/** A world or server can have its own HUD and theme. Everywhere else the usual ones come back. */
final class HudPresets {
    private static Object level;
    /** The world you are in, if it has its own. */
    private static String world;
    private static Settings.Look usual;

    private HudPresets() {}

    static boolean own() {
        return world != null;
    }

    /** What the HUD is like elsewhere, or null if that is what you see. */
    static Settings.Look usual() {
        return usual;
    }

    static boolean possible(Minecraft mc) {
        return mc.level != null && !Places.world(mc).equals(Places.OTHER);
    }

    static void tick(Minecraft mc) {
        if (mc.level == level) {
            return;
        }
        level = mc.level;
        String here = possible(mc) ? Places.world(mc) : null;
        if (here == null ? world == null : here.equals(world)) {
            return; // only another dimension
        }
        if (world != null) {
            Settings.LOOKS.put(world, now());
            use(usual);
            world = null;
            usual = null;
        }
        Settings.Look look = here == null ? null : Settings.LOOKS.get(here);
        if (look != null) {
            usual = now();
            world = here;
            use(look);
        }
        if (Boolean.getBoolean("piclient.test")) {
            LoggerFactory.getLogger("Pi Client").info("HUD: {} here, FPS {}", world == null ? "the usual one" : "its own", Feature.FPS.on() ? "on" : "off");
        }
    }

    static void toggle(Minecraft mc) {
        if (!possible(mc)) {
            return;
        }
        if (world == null) {
            usual = now();
            world = Places.world(mc);
        } else {
            Settings.LOOKS.remove(world);
            use(usual);
            world = null;
            usual = null;
        }
        Settings.save();
    }

    /** Before the settings are written. */
    static void saved() {
        if (world != null) {
            Settings.LOOKS.put(world, now());
        }
    }

    private static Settings.Look now() {
        Settings.Look look = new Settings.Look();
        for (Feature f : Feature.values()) {
            if (f.tab == Feature.Tab.HUD) {
                look.features.put(f.name(), f.on());
            }
        }
        Settings.POSITIONS.forEach((f, at) -> look.positions.put(f.name(), at.clone()));
        look.hudSize = Settings.hudSize;
        look.theme = Settings.theme.name();
        return look;
    }

    private static void use(Settings.Look look) {
        Settings.POSITIONS.clear();
        for (Feature f : Feature.values()) {
            if (f.tab != Feature.Tab.HUD) {
                continue;
            }
            f.set(look.features.getOrDefault(f.name(), f.byDefault));
            float[] at = look.positions.get(f.name());
            if (at != null && at.length == 2 && Float.isFinite(at[0]) && Float.isFinite(at[1])) {
                Settings.POSITIONS.put(f, at.clone());
            }
        }
        Settings.hudSize = Math.clamp(look.hudSize, Settings.HUD_SIZES[0], Settings.HUD_SIZES[Settings.HUD_SIZES.length - 1]);
        for (Theme theme : Theme.values()) {
            if (theme.name().equals(look.theme)) {
                Settings.theme = theme;
            }
        }
    }
}
