package dev.piclient;

import java.awt.Color;

/** The colors of the menu and the HUD. */
public enum Theme {
    EMBER("Ember", 0xFF8A3D, 0x1B1D22, 0x2A2D35, 0xFFFFFF),
    RASPBERRY("Raspberry", 0xF0467A, 0x21161B, 0x35232B, 0xFFFFFF),
    OCEAN("Ocean", 0x3DB2FF, 0x111C28, 0x1C2C3D, 0xFFFFFF),
    FOREST("Forest", 0x5FCB64, 0x141E17, 0x213026, 0xFFFFFF),
    GRAPE("Grape", 0xB07CFF, 0x1C1727, 0x2C253C, 0xFFFFFF),
    GOLD("Gold", 0xF2C230, 0x1E1B13, 0x312C1F, 0xFFFFFF),
    LIGHT("Light", 0x2F6FDE, 0xECEEF2, 0xD3D7DF, 0x202329),
    MINT("Mint", 0x3FE0B5, 0x111F1C, 0x1D322D, 0xFFFFFF),
    LAVA("Lava", 0xFF5346, 0x211413, 0x35211F, 0xFFFFFF),
    SAKURA("Sakura", 0xFF9EC6, 0x231A20, 0x382A33, 0xFFFFFF),
    MONO("Mono", 0xDADADA, 0x141414, 0x272727, 0xFFFFFF),
    RAINBOW("Rainbow", 0, 0x17181C, 0x26282E, 0xFFFFFF);

    public final String title;
    private final int accent;
    private final int panel;
    private final int button;
    private final int text;

    Theme(String title, int accent, int panel, int button, int text) {
        this.title = title;
        this.accent = accent;
        this.panel = panel;
        this.button = button;
        this.text = text;
    }

    public int accent() {
        if (this == RAINBOW) {
            return Color.HSBtoRGB(System.currentTimeMillis() % 8000 / 8000f, 0.6f, 1f);
        }
        return 0xFF000000 | accent;
    }

    public int panel() {
        return 0xE8000000 | panel;
    }

    public int border() {
        return mix(panel, text, 0.2f);
    }

    public int button() {
        return 0xFF000000 | button;
    }

    public int hover() {
        return mix(button, text, 0.12f);
    }

    /** A selected button: enough of the accent to see it, and still easy to read. */
    public int selected() {
        return mix(button, accent(), this == LIGHT ? 0.35f : 0.5f);
    }

    public int text() {
        return 0xFF000000 | text;
    }

    public int quietText() {
        return mix(panel, text, 0.7f);
    }

    public int switchOff() {
        return mix(button, text, 0.3f);
    }

    /** Behind the HUD: see-through, so the game stays visible. */
    public int hudBack() {
        return Feature.HUD_BACK.on() ? (this == LIGHT ? 0xB0000000 : 0x90000000) | panel : 0;
    }

    public int hudText() {
        if (Feature.HUD_COLOR.on()) {
            return accent();
        }
        return Feature.HUD_BACK.on() ? text() : 0xFFFFFFFF; // dark text needs its light background
    }

    static int onTop(int color) {
        int light = (color >> 16 & 255) * 3 + (color >> 8 & 255) * 6 + (color & 255);
        return light > 1300 ? 0xFF202020 : 0xFFFFFFFF;
    }

    private static int mix(int from, int to, float share) {
        int out = 0xFF;
        for (int shift = 16; shift >= 0; shift -= 8) {
            int a = from >> shift & 255;
            int b = to >> shift & 255;
            out = out << 8 | Math.round(a + (b - a) * share);
        }
        return out;
    }
}
