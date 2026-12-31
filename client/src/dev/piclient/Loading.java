package dev.piclient;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Locale;
import java.util.function.DoubleSupplier;
import net.fabricmc.loader.api.FabricLoader;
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
    /** The logo turns twice, faster and faster, and bounces back from where it is upright. Then all over again. In seconds. */
    private static final double SPIN = 0.7;
    private static final double AGAIN = 1.86;
    /** How long each bounce takes, and how many degrees it goes back. */
    private static final double[][] BOUNCES = {{0.42, 55}, {0.3, 28}, {0.2, 12}, {0.12, 4}};
    static final Identifier LOGO = texture("logo");
    static final Identifier TITLE = texture("title");
    static final Identifier PARTS = texture("parts");
    /** Which animation. The launcher has the same setting, so it is a file of its own that both read and write. */
    private static final Path CHOICE = System.getProperty("piclient.loading") != null ? Path.of(System.getProperty("piclient.loading"))
            : FabricLoader.getInstance().getConfigDir().resolve("pi-client-loading-style.txt");
    private static final long BEGAN = System.nanoTime();
    private static volatile LoadingArt.Style style;
    private static long over; // when everything was there
    /** The characters from space to ~, 16 in a row. */
    static final Identifier FONT = texture("font");
    /** Bars that are lit in each digit: top, upper left, upper right, middle, lower left, lower right, bottom. */
    private static final int[] DIGITS = {0b1110111, 0, 0b1011101, 0b1011011, 0b0111010, 0b1101011, 0b1101111, 0b1010010, 0b1111111, 0b1111011};

    /** How far the game says it is, from 0 to 1. */
    public static volatile DoubleSupplier progress = () -> 0;

    /** What it is drawn on: the game's own screen, or a thread's. */
    public interface Paper {
        int width();

        int height();

        /** Turned by an angle to the right. */
        void push(float x, float y, float scale, float angle);

        void pop();

        void fill(int x1, int y1, int x2, int y2, int color);

        void picture(Identifier texture, int x, int y, int w, int h);

        /** A part of {@link #PARTS}, for {@link LoadingArt}. */
        void quad(int u, int v, int w, int h, double x, double y, double ux, double uy, double vx, double vy, int color);
    }

    private Loading() {}

    private static Identifier texture(String name) {
        return Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "textures/loading/" + name + ".png");
    }

    /** seen: from 0 to 1, how far it has faded in or not yet faded out. */
    public static void draw(Paper g, float progress, float seen) {
        long now = System.nanoTime();
        if (progress < 1 || seen == 1) {
            over = 0;
        } else if (over == 0) {
            over = now;
        }
        screen(g, g.width(), g.height(), style(), (now - BEGAN) / 1e9, Math.clamp(progress, 0, 1), over == 0 ? 0 : (now - over) / 1e9);
        if (seen < 1) {
            g.fill(0, 0, g.width(), g.height(), Math.round((1 - seen) * 255) << 24 | BACK & 0xFFFFFF);
        }
    }

    private static void screen(Paper g, int width, int height, LoadingArt.Style style, double time, double progress, double done) {
        if (style == LoadingArt.Style.CLASSIC) {
            design(g, width, height);
            logo(g, time % AGAIN);
            g.picture(TITLE, 568, 400, 304, 60);
            percent(g, (int) Math.round(progress * 100));
            bar(g, (float) progress);
        } else {
            float scale = Math.min(width / 640f, height / 360f);
            float x = (width - 640 * scale) / 2;
            float y = (height - 360 * scale) / 2;
            g.push(x, y, scale, 0);
            new LoadingArt(g::quad, -x / scale, -y / scale, 640 + x / scale, 360 + y / scale).draw(style, time, progress, done);
        }
        g.pop();
    }

    /** As if it loaded for 3 seconds, again and again. */
    static void preview(Canvas g, int x, int y, int width, int height, LoadingArt.Style style, double time) {
        double at = time % 5;
        g.clip(x, y, x + width, y + height);
        g.fill(x, y, x + width, y + height, BACK);
        g.push(x, y, 1);
        screen(g, width, height, style, time, Math.clamp((at - 0.15) / 3.16, 0, 1), Math.max(0, at - 3.31));
        g.pop();
        g.unclip();
    }

    static LoadingArt.Style style() {
        if (style == null) {
            style = LoadingArt.Style.CLASSIC;
            try {
                style = LoadingArt.Style.valueOf(Files.readString(CHOICE).trim().toUpperCase(Locale.ROOT));
            } catch (IOException | IllegalArgumentException e) {
                // not chosen yet, or by a newer version
            }
        }
        return style;
    }

    static void choose(LoadingArt.Style chosen) {
        style = chosen;
        try {
            Files.createDirectories(CHOICE.getParent());
            Files.writeString(CHOICE, chosen.name().toLowerCase(Locale.ROOT));
        } catch (IOException e) {
            Lobby.LOG.warn("Could not save the loading screen", e);
        }
    }

    /** From here on, all places are those of the drawing, until pop. */
    static void design(Paper g, int width, int height) {
        float scale = Math.min(width / (float) WIDE, height / (float) HIGH);
        g.push((width - WIDE * scale) / 2, (height - HIGH * scale) / 2, scale, 0);
    }

    private static void logo(Paper g, double time) {
        double part = Math.min(1, time / SPIN);
        double degrees = 720 * part * part;
        double since = time - SPIN;
        for (double[] bounce : BOUNCES) {
            double of = Math.clamp(since / bounce[0], 0.0, 1.0);
            degrees -= 4 * bounce[1] * of * (1 - of); // never beyond upright
            since -= bounce[0];
        }
        g.push(720, 220, 1, (float) Math.toRadians(degrees));
        g.picture(LOGO, -128, -128, 256, 256);
        g.pop();
    }

    private static void bar(Paper g, float progress) {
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
    private static void stairs(Paper g, int x1, int y1, int x2, int y2, int color, int end) {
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

    private static void percent(Paper g, int percent) {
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
        hollow(g, x, 592);
        hollow(g, x + 21, 625);
        for (int i = 0; i < 6; i++) {
            g.fill(x + 26 - i * 5, 592 + i * 8, x + 37 - i * 5, 600 + i * 8 + (i == 5 ? 1 : 0), 0xFFFFFFFF);
        }
    }

    /** A white box with a hole. */
    private static void hollow(Paper g, int x, int y) {
        g.fill(x, y, x + 16, y + 5, -1);
        g.fill(x, y + 11, x + 16, y + 16, -1);
        g.fill(x, y + 5, x + 5, y + 11, -1);
        g.fill(x + 11, y + 5, x + 16, y + 11, -1);
    }

    private static void digit(Paper g, int digit, int x, int y) {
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
