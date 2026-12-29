package dev.piclient;

import net.minecraft.client.gui.Font;

/** toggle: draws a switch. feature: the one that a right click gives a key. color: a small square, or 0. */
record Button(int x, int y, int w, int h, String label, boolean toggle, Feature feature, int color, boolean lit, String about, Runnable click) {
    Button(int x, int y, int w, int h, String label, boolean lit, String about, Runnable click) {
        this(x, y, w, h, label, false, null, 0, lit, about, click);
    }

    boolean has(double mx, double my) {
        return mx >= x && mx < x + w && my >= y && my < y + h;
    }

    void draw(Canvas g, Font font, boolean hover) {
        Theme theme = Settings.theme;
        boolean filled = lit && !toggle;
        g.fill(x, y, x + w, y + h, filled ? theme.selected() : hover ? theme.hover() : theme.button());
        int textY = y + (h - 8) / 2;
        if (!toggle) {
            g.text(font, label, x + (w - font.width(label)) / 2, textY, theme.text(), false);
        } else {
            g.text(font, font.plainSubstrByWidth(label, w - 36), x + 6, textY, theme.text(), false);
            int sx = x + w - 26;
            int sy = y + (h - 10) / 2;
            g.fill(sx, sy, sx + 20, sy + 10, lit ? theme.accent() : theme.switchOff());
            int knob = lit ? sx + 11 : sx + 1;
            g.fill(knob, sy + 1, knob + 8, sy + 9, 0xFFFFFFFF);
        }
        if (color != 0) {
            g.fill(x + 5, y + 4, x + 15, y + 14, color);
        }
    }
}
