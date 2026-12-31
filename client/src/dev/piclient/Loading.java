package dev.piclient;

import net.minecraft.resources.Identifier;

/** Pi Client's own loading screen. All places are those of its drawing, which is 1440 wide and 810 high. */
public final class Loading {
    public static final int BACK = 0xFF181818;
    private static final int WIDE = 1440;
    private static final int HIGH = 810;
    private static final int LEFT = 82;
    private static final int RIGHT = 1358;
    private static final int TOP = 658;
    private static final int BOTTOM = 730;
    private static final int EDGE = 16;
    private static final int STEP = 8; // the corners of the bar are stairs of this size
    private static final int BLOCK = 40;
    /** The logo turns twice, and when it is upright again it jumps twice. Then all over again. In seconds. */
    private static final double SPIN = 0.85;
    private static final double JUMP = 0.36;
    private static final double SMALL_JUMP = 0.22;
    private static final double AGAIN = 1.65;
    private static final Identifier LOGO = texture("logo");
    private static final Identifier TITLE = texture("title");
    /** Bars that are lit in each digit: top, upper left, upper right, middle, lower left, lower right, bottom. */
    private static final int[] DIGITS = {0b1110111, 0, 0b1011101, 0b1011011, 0b0111010, 0b1101011, 0b1101111, 0b1010010, 0b1111111, 0b1111011};

    private Loading() {}

    private static Identifier texture(String name) {
        return Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "textures/loading/" + name + ".png");
    }

    /** seen: from 0 to 1, how far it has faded in or not yet faded out. */
    public static void draw(Canvas g, float progress, float seen) {
        float scale = Math.min(g.width() / (float) WIDE, g.height() / (float) HIGH);
        g.push((g.width() - WIDE * scale) / 2, (g.height() - HIGH * scale) / 2, scale, 0);
        logo(g, System.nanoTime() / 1e9 % AGAIN);
        g.picture(TITLE, 568, 400, 304, 60);
        percent(g, Math.clamp(Math.round(progress * 100), 0, 100));
        bar(g, progress);
        g.pop();
        if (seen < 1) {
            g.fill(0, 0, g.width(), g.height(), Math.round((1 - seen) * 255) << 24 | BACK & 0xFFFFFF);
        }
    }

    private static void logo(Canvas g, double time) {
        double part = Math.min(1, time / SPIN);
        double jumping = time - SPIN;
        double high = jump(jumping, JUMP, 46) + jump(jumping - JUMP, SMALL_JUMP, 15);
        double flat = landing(jumping, 0.1) + landing(jumping - JUMP, 0.16) + landing(jumping - JUMP - SMALL_JUMP, 0.07);
        int wide = (int) Math.round(256 * (1 + flat));
        int tall = (int) Math.round(256 * (1 - flat));
        // Its lowest corner, 122 below the middle, stays on the ground while it is flat
        g.push(720, (float) (220 - high + 122 * flat), 1, (float) (4 * Math.PI * part * part * (3 - 2 * part)));
        g.picture(LOGO, -wide / 2, -tall / 2, wide, tall);
        g.pop();
    }

    private static double jump(double time, double length, double height) {
        double part = Math.clamp(time / length, 0, 1);
        return 4 * height * part * (1 - part);
    }

    /** It is flattest at the moment it lands. */
    private static double landing(double time, double most) {
        return most * Math.max(0, 1 - Math.abs(time) / 0.07);
    }

    private static void bar(Canvas g, float progress) {
        stairs(g, LEFT, TOP, RIGHT, BOTTOM, 0xFF000000, RIGHT);
        int left = LEFT + EDGE;
        int right = RIGHT - EDGE;
        int top = TOP + EDGE;
        int bottom = BOTTOM - EDGE;
        stairs(g, left, top, right, bottom, 0xFF1B1F2A, right);
        // It grows by a quarter of a block at a time
        int end = progress >= 0.995f ? right : left + Math.round((right - left) * progress / (BLOCK / 4)) * (BLOCK / 4);
        stairs(g, left, top, right, bottom, 0xFFC2185B, end);
        g.fill(Math.min(left + 2 * STEP, end), top, Math.min(right - 2 * STEP, end), top + STEP, 0xFFD93A78);
        g.fill(Math.min(left + 2 * STEP, end), bottom - STEP, Math.min(right - 2 * STEP, end), bottom, 0xFF8E1246);
        for (int x = left + BLOCK; x < Math.min(end, right - STEP); x += BLOCK) {
            g.fill(x - 2, top, x + 2, bottom, 0xFF8E1246);
        }
    }

    /** A box with stairs for corners, of which only what is left of the end is drawn. */
    private static void stairs(Canvas g, int x1, int y1, int x2, int y2, int color, int end) {
        for (int i = 2; i >= 0; i--) {
            int in = i * STEP;
            int down = i == 0 ? 2 * STEP : i == 1 ? STEP : 0;
            if (y2 - y1 <= 5 * STEP) { // not high enough for so many stairs
                down = i == 0 ? STEP : 0;
            }
            int right = Math.min(x2 - in, end);
            if (right > x1 + in) {
                g.fill(x1 + in, y1 + down, right, y2 - down, color);
            }
        }
    }

    private static void percent(Canvas g, int percent) {
        String digits = String.valueOf(percent);
        int width = 38;
        for (char c : digits.toCharArray()) {
            width += c == '1' ? 16 : 40;
        }
        int x = 720 - width / 2;
        for (char c : digits.toCharArray()) {
            digit(g, c - '0', x, 592);
            x += c == '1' ? 16 : 40;
        }
        g.outlined(x, 592, 16, 16, 5);
        g.outlined(x + 21, 625, 16, 16, 5);
        for (int i = 0; i < 6; i++) {
            g.fill(x + 26 - i * 5, 592 + i * 8, x + 37 - i * 5, 600 + i * 8 + (i == 5 ? 1 : 0), 0xFFFFFFFF);
        }
    }

    private static void digit(Canvas g, int digit, int x, int y) {
        int white = 0xFFFFFFFF;
        if (digit == 1) {
            g.fill(x, y, x + 12, y + 49, white);
            return;
        }
        int bars = DIGITS[digit];
        int[][] places = {{0, 0, 36, 11}, {0, 0, 12, 30}, {24, 0, 36, 30}, {0, 19, 36, 30}, {0, 19, 12, 49}, {24, 19, 36, 49}, {0, 38, 36, 49}};
        for (int i = 0; i < places.length; i++) {
            if ((bars >> 6 - i & 1) != 0) {
                g.fill(x + places[i][0], y + places[i][1], x + places[i][2], y + places[i][3], white);
            }
        }
    }
}
