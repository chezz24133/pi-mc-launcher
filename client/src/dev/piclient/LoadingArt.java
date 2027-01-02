package dev.piclient;

/**
 * The loading animations, drawn as boxes and parts of one picture. The same as in src/pi_mc_launcher/game/loading_art.py, where more is
 * said about them; tests/unit/test_loading_art.py compares both. All places are those of a drawing that is 640 wide and 360 high.
 */
public final class LoadingArt {
    /** A part of the picture, then the corner and the two sides of where it goes, then the color. */
    public interface Quad {
        void draw(int u, int v, int w, int h, double x, double y, double ux, double uy, double vx, double vy, int color);
    }

    public enum Style {
        CLASSIC("Spin and bounce", "The logo spins fast and swings back"),
        BOUNCE("Bounce", "The block jumps, and fills your hotbar"),
        BUILD("Build", "27 blocks fall into place"),
        FILL("Fill", "The logo fills up with color"),
        ORBIT("Orbit", "Eight small blocks fly around it"),
        TWIST("Twist", "Three layers that turn like a puzzle"),
        ROLL("Roll", "The block rolls along and leaves grass behind"),
        PIXELS("Pixels", "Flying pixels become the logo"),
        SPIN("Spin", "The block turns in 3D"),
        RING("Ring", "A ring of squares closes around it"),
        WAVE("Wave", "Nine blocks jump in a wave"),
        MINE("Mine", "Cracks grow until the block breaks"),
        DAY("Day and night", "Sun, moon and stars pass over it");

        public final String title;
        public final String about;

        Style(String title, String about) {
            this.title = title;
            this.about = about;
        }
    }

    /** Where it is in the picture, with PAD empty around it. */
    private enum Part {
        LOGO(0, 0, 528, 528), GREY(528, 0, 528, 528), DIM(1056, 0, 272, 272), FACE(1328, 0, 272, 272), DISC(1600, 0, 272, 272),
        SIDE(1056, 272, 272, 272), SLAB(1328, 272, 272, 272), TOP(1600, 272, 272, 272), TITLE(0, 528, 624, 136), MARK(624, 544, 272, 272),
        PINK(896, 544, 272, 316), GREEN(1168, 544, 272, 316), FRONT(1440, 544, 272, 272);

        final int u;
        final int v;
        final int w;
        final int h;

        Part(int u, int v, int w, int h) {
            this.u = u;
            this.v = v;
            this.w = w;
            this.h = h;
        }
    }

    public static final int WIDE = 2048;
    public static final int HIGH = 1024;
    /** A white dot of the picture. */
    public static final int WHITE_U = 1886;
    public static final int WHITE_V = 14;
    private static final int PAD = 8;
    private static final int[] DIGITS = {0b1110111, 0, 0b1011101, 0b1011011, 0b0111010, 0b1101011, 0b1101111, 0b1010010, 0b1111111, 0b1111011};
    private static final int[][] BARS = {{0, 0, 36, 11}, {0, 0, 12, 30}, {24, 0, 36, 30}, {0, 19, 36, 30}, {0, 19, 12, 49}, {24, 19, 36, 49}, {0, 38, 36, 49}};
    private static final int[][] HOLLOW = {{0, 0, 16, 5}, {0, 11, 16, 5}, {0, 5, 5, 6}, {11, 5, 5, 6}};
    private static final int EDGE = 0xFF1B1F2A;
    private static final int GREEN = 0xFF4CC262;
    private static final int GRASS = 0xFF37994A;
    private static final int PINK = 0xFFC2185B;
    private static final int WINE = 0xFF8E1246;
    private static final int ROSE = 0xFFD93A78;
    private static final int EMPTY = 0xFF373B48;
    private static final int BLACK = 0xFF090909;
    private static final int SHADE = 0xFF0C0C0C;
    private static final int WHITE = 0xFFFFFFFF;

    private final Quad quad;
    private final double left;
    private final double top;
    private final double right;
    private final double bottom;

    /** left to bottom: what can be seen, which is more than the drawing if the window has another shape. */
    public LoadingArt(Quad quad, double left, double top, double right, double bottom) {
        this.quad = quad;
        this.left = left;
        this.top = top;
        this.right = right;
        this.bottom = bottom;
    }

    private static double clamp(double x) {
        return Math.max(0, Math.min(1, x));
    }

    private static double smooth(double x) {
        x = clamp(x);
        return x * x * (3 - 2 * x);
    }

    private static double mod(double a, double b) {
        return a - Math.floor(a / b) * b;
    }

    private static double chance(int n) {
        long h = n * 2654435761L & 0xFFFFFFFFL;
        h ^= h >> 15;
        h = h * 2246822519L & 0xFFFFFFFFL;
        h ^= h >> 13;
        return h / 4294967296.0;
    }

    private static int mix(int a, int b, double part) {
        int color = 0;
        for (int shift = 24; shift >= 0; shift -= 8) {
            int x = a >> shift & 255;
            int y = b >> shift & 255;
            color |= (int) Math.floor(x + (y - x) * part + 0.5) << shift;
        }
        return color;
    }

    private static int fade(int color, double seen) {
        return (int) Math.floor((color >>> 24) * clamp(seen) + 0.5) << 24 | color & 0xFFFFFF;
    }

    private static int logoColor(double x, double y) {
        double d = Math.abs(x - 64);
        if (d > 48 || y < 8 + d * 26 / 48 || y > 120 - d * 26 / 48) {
            return 0;
        }
        if (d > 40 || y < 16 + d * 0.55 || y > 110 - d * 0.55) {
            return EDGE;
        }
        double deep = y - 60 + d * 0.55;
        if (deep <= 0) {
            return x >= 55 && Math.abs(y - 38) <= (73 - x) / 2 ? WHITE : GREEN;
        }
        boolean grass = deep < new int[] {12, 18, 12, 17, 17}[(int) (d / 10)];
        return grass ? x < 64 ? GRASS : 0xFF2A7A3A : x < 64 ? PINK : WINE;
    }

    private void part(Part p, double x, double y, double ux, double uy, double vx, double vy, int color) {
        double a = PAD / (double) (p.w - 2 * PAD);
        double b = PAD / (double) (p.h - 2 * PAD);
        quad.draw(p.u, p.v, p.w, p.h, x - a * ux - b * vx, y - a * uy - b * vy, ux * (1 + 2 * a), uy * (1 + 2 * a), vx * (1 + 2 * b), vy * (1 + 2 * b), color);
    }

    private void picture(Part p, double x, double y, double w, double h, int color) {
        part(p, x, y, w, 0, 0, h, color);
    }

    private void slanted(double x, double y, double ux, double uy, double vx, double vy, int color) {
        quad.draw(WHITE_U, WHITE_V, 1, 1, x, y, ux, uy, vx, vy, color);
    }

    private void box(double x, double y, double w, double h, int color) {
        slanted(x, y, w, 0, 0, h, color);
    }

    private void square(double x, double y, double size, double angle, int color) {
        double a = Math.cos(angle) * size;
        double b = Math.sin(angle) * size;
        part(Part.FACE, x - (a - b) / 2, y - (a + b) / 2, a, b, -b, a, color);
    }

    private void logo(Part p, double x, double y, double scale, int color, double wide, double high) {
        picture(p, x - 64 * scale * wide, y - 63 * scale * high, 128 * scale * wide, 128 * scale * high, color);
    }

    private void logo(Part p, double x, double y, double scale) {
        logo(p, x, y, scale, WHITE, 1, 1);
    }

    private void shadow(double x, double y, double rx, double ry, double seen) {
        picture(Part.DISC, x - rx, y - ry, 2 * rx, 2 * ry, fade(SHADE, seen));
    }

    private void title(double y, double scale) {
        picture(Part.TITLE, 320 - 67.5 * scale, y - 2.2 * scale, 135 * scale, 26.7 * scale, WHITE);
    }

    private void percent(double y, double progress) {
        String digits = String.valueOf((int) Math.floor(progress * 100 + 0.5));
        double s = 0.45;
        int wide = 38;
        for (char c : digits.toCharArray()) {
            wide += c == '1' ? 16 : 40;
        }
        double x = 320 - wide / 2 * s;
        for (char c : digits.toCharArray()) {
            if (c == '1') {
                box(x, y, 12 * s, 49 * s, WHITE);
            }
            for (int i = 0; i < BARS.length; i++) {
                if ((DIGITS[c - '0'] >> 6 - i & 1) != 0) {
                    int[] b = BARS[i];
                    box(x + b[0] * s, y + b[1] * s, (b[2] - b[0]) * s, (b[3] - b[1]) * s, WHITE);
                }
            }
            x += (c == '1' ? 16 : 40) * s;
        }
        for (int i = 0; i < 2; i++) {
            for (int[] b : HOLLOW) {
                box(x + (i * 21 + b[0]) * s, y + (i * 33 + b[1]) * s, b[2] * s, b[3] * s, WHITE);
            }
        }
        for (int i = 0; i < 6; i++) {
            box(x + (26 - i * 5) * s, y + i * 8 * s, 11 * s, (i == 5 ? 9 : 8) * s, WHITE);
        }
    }

    /** What is on the upper side of a block. */
    private enum Lid { MARK, GRASS, PLAIN }

    private void solid(double x, double y, double radius, double high, double angle, Part side, Lid lid, boolean dim, double edge) {
        double tilt = 0.55;
        int quarter = (int) Math.floor(angle / (Math.PI / 2) + 0.5);
        double turned = angle - (quarter + 1) * Math.PI / 2;
        double[][] at = new double[4][];
        for (int k = 0; k < 4; k++) {
            at[k] = new double[] {x + radius * Math.cos(turned + k * Math.PI / 2), y + radius * tilt * Math.sin(turned + k * Math.PI / 2)};
        }
        if (edge != 0) {
            around(new double[][] {at[0], at[1], {at[1][0], at[1][1] + high}, {at[2][0], at[2][1] + high}, {at[3][0], at[3][1] + high}, at[3]}, edge);
        }
        for (int i = 0; i < 2; i++) {
            double[] a = at[3 - i];
            double[] b = at[2 - i];
            double light = clamp((b[1] - a[1]) / (2 * radius * tilt) * 0.95 + 0.52);
            int shade = dim ? mix(0xFF353945, 0xFF383C4B, light) : side != Part.FACE ? mix(0xFFBBBBBB, WHITE, light) : mix(WINE, PINK, light);
            part(dim ? Part.FACE : side, a[0], a[1], b[0] - a[0], b[1] - a[1], 0, high, shade);
        }
        double[] first = at[Math.floorMod(quarter, 4)];
        double[] after = at[Math.floorMod(quarter + 1, 4)];
        double[] before = at[Math.floorMod(quarter + 3, 4)];
        int shade = dim ? 0xFF3D4250 : lid == Lid.PLAIN ? ROSE : lid == Lid.GRASS ? GREEN : WHITE;
        part(dim || lid != Lid.MARK ? Part.FACE : Part.TOP, first[0], first[1], after[0] - first[0], after[1] - first[1], before[0] - first[0],
                before[1] - first[1], shade);
    }

    private void around(double[][] hull, double edge) {
        double[][] lines = new double[6][];
        for (int i = 0; i < 6; i++) {
            double[] p = hull[i];
            double[] q = hull[(i + 1) % 6];
            double dx = q[0] - p[0];
            double dy = q[1] - p[1];
            double length = Math.hypot(dx, dy);
            double nx = dy / length;
            double ny = -dx / length;
            lines[i] = new double[] {nx, ny, nx * p[0] + ny * p[1] + edge};
        }
        double[][] out = new double[6][];
        for (int i = 0; i < 6; i++) {
            double[] a = lines[(i + 5) % 6];
            double[] b = lines[i];
            double by = a[0] * b[1] - a[1] * b[0];
            out[i] = Math.abs(by) < 1e-6 ? hull[i] : new double[] {(a[2] * b[1] - a[1] * b[2]) / by, (a[0] * b[2] - a[2] * b[0]) / by};
        }
        for (int i = 1; i < 6; i += 2) {
            double[] a = out[i - 1];
            double[] b = out[i];
            double[] c = out[(i + 1) % 6];
            part(Part.FACE, b[0], b[1], a[0] - b[0], a[1] - b[1], c[0] - b[0], c[1] - b[1], EDGE);
        }
    }

    /** t: seconds since it began. p: how far loading is, from 0 to 1. done: seconds since that is over. Nothing for the classic one. */
    public void draw(Style style, double t, double p, double done) {
        switch (style) {
            case CLASSIC -> { }
            case BOUNCE -> bounce(t, p);
            case BUILD -> build(p, done);
            case FILL -> fill(t, p);
            case ORBIT -> orbit(t, p);
            case TWIST -> twist(t, p);
            case ROLL -> roll(p);
            case PIXELS -> pixels(t, p);
            case SPIN -> spin(t, p);
            case RING -> ring(t, p);
            case WAVE -> wave(t, p);
            case MINE -> mine(t, p, done);
            case DAY -> day(t, p);
        }
    }

    private void bounce(double t, double p) {
        double part = mod(t, 1);
        double high = 4 * part * (1 - part);
        double flat = clamp(1 - high / 0.2);
        flat *= flat;
        shadow(320, 165.5, 67 - 26 * high, 20 - 7.5 * high, 1);
        double squeezed = 1 - 0.2 * flat;
        logo(Part.LOGO, 320, 163 - 67 * high - 43 * squeezed, 0.92, WHITE, 1 + 0.16 * flat, squeezed);
        title(193, 1);
        for (int i = 0; i < 10; i++) {
            double x = 115.7 + i * 40.9;
            double full = clamp((p * 10 - i - 0.8) * 5);
            box(x, 275.5, 39, 39, BLACK);
            box(x + 2, 277.5, 35, 35, full > 0 ? 0xFF495160 : EMPTY);
            if (full > 0) {
                double size = full + 0.5 * Math.sin(full * Math.PI);
                solid(x + 19.5, 295 - 7 * size, 11.3 * size, 14 * size, 0, Part.SIDE, Lid.MARK, false, 0);
            }
        }
    }

    private void build(double p, double done) {
        double whole = clamp((done - 0.4) / 0.2);
        shadow(320, 178, 84, 25, 1 - whole);
        if (whole < 1) {
            for (int i = 0; i < 27; i++) {
                double fall = clamp((p - i / 27.0 * 0.86) / 0.13);
                if (fall <= 0) {
                    break;
                }
                int level = i / 9;
                int a = i / 3 % 3;
                int b = i % 3;
                double x = 320 + (a - b) * 21.67;
                double y = 124.5 - level * 27 + (a + b) * 11.92 - 170 * (1 - fall * fall);
                picture(level == 2 ? Part.GREEN : Part.PINK, x - 21.67, y - 17.8, 43.34, 50.84, fade(WHITE, clamp(fall * 5)));
            }
        }
        double drop = clamp(done / 0.15);
        if (done > 0 && whole < 1) {
            picture(Part.MARK, 303.5, 73.5 - 110 * (1 - drop * drop), 31, 32, WHITE);
        }
        if (whole > 0) {
            logo(Part.LOGO, 320, 129, 1.625 * (1 + 0.07 * Math.sin(clamp((done - 0.4) / 0.4) * Math.PI)), fade(WHITE, whole), 1, 1);
        }
        double since = (done - 0.15) / 0.5;
        if (since > 0 && since < 1) {
            for (int i = 0; i < 40; i++) {
                double way = i * 2 * Math.PI / 40 + chance(i);
                double far = 35 + 95 * Math.sqrt(since) * (0.6 + 0.6 * chance(i + 50));
                double size = 8 * (1 - since) * (0.5 + chance(i + 90));
                box(320 + far * Math.cos(way) - size / 2, 88 + far * 0.55 * Math.sin(way) + 40 * since * since - size / 2, size, size,
                        i % 3 == 0 ? WHITE : i % 3 == 1 ? 0xFFD8D8D8 : GREEN);
            }
        }
        title(223, 1);
        percent(271, p);
    }

    private static double level(double x, double t, double p) {
        return 193 - 176 * p + 4 * Math.sin(x * 0.075 + t * 5) + 2 * Math.sin(x * 0.13 - t * 3.3);
    }

    private void fill(double t, double p) {
        double scale = 1.5125;
        double y0 = 109.75 - 63 * scale;
        logo(Part.GREY, 320, 109.75, scale);
        for (int i = 0; i < 96; i++) {
            double x = 247.4 + i * scale;
            double d = Math.abs(i + 0.5 - 48);
            double y = level(x + scale / 2, t, p);
            int row = Math.max(0, Math.min(512, (int) Math.ceil((y - y0) / scale * 4)));
            if (row < 480) {
                quad.draw(PAD + 64 + i * 4, PAD + row, 8, 512 - row, x, y0 + row * scale / 4, 2 * scale, 0, 0, (512 - row) * scale / 4, WHITE);
            }
            if (y > y0 + (8 + d * 26 / 48) * scale && y < y0 + (120 - d * 26 / 48) * scale) {
                double before = level(x, t, p);
                slanted(x, before - 1.4, scale, level(x + scale, t, p) - before, 0, 2.8, WHITE);
            }
        }
        title(219, 1);
        percent(271, p);
    }

    private void orbit(double t, double p) {
        double[] deep = new double[8];
        Integer[] order = new Integer[8];
        for (int i = 0; i < 8; i++) {
            deep[i] = Math.sin((t + i * 0.5) * Math.PI / 2);
            order[i] = i;
        }
        java.util.Arrays.sort(order, java.util.Comparator.comparingDouble(i -> deep[i]));
        boolean middle = false;
        for (int i : order) {
            if (deep[i] > 0 && !middle) {
                middle = true;
                logo(Part.LOGO, 320, 96 + 2.5 * Math.sin(t * Math.PI), 0.92);
            }
            double size = 11 + 3 * deep[i];
            solid(320 + 148 * Math.cos((t + i * 0.5) * Math.PI / 2), 98 + 40 * deep[i] - size * 0.63, size, size * 1.25, t * Math.PI, Part.SIDE, Lid.GRASS,
                    p * 8 < i + 1, size * 0.2);
        }
        title(197, 1);
        percent(245, p);
        box(186.5, 293, 267, 6, EMPTY);
        box(186.5, 293, 267 * p, 6, PINK);
    }

    private void twist(double t, double p) {
        shadow(320, 166.5, 76, 22.5, 1);
        double turn = Math.floor(t);
        double part = mod(t, 1);
        double apart = 5.5 * (smooth(part / 0.35) - smooth((part - 0.8) / 0.2));
        double[] begin = {0.12, 0.18, 0.46};
        for (int i = 0; i < 3; i++) {
            double angle = (turn + smooth((part - begin[i]) / 0.35)) * Math.PI / 2;
            solid(320, 73.65 + 17.9 * (2 - i) + apart * 2 * (1 - i), 43, 17.9, angle, i == 2 ? Part.SLAB : Part.FACE, i == 2 ? Lid.MARK : Lid.PLAIN, false, 9.5);
        }
        title(197, 1);
        percent(245, p);
        int[] colors = {WINE, PINK, GREEN};
        for (int i = 0; i < 3; i++) {
            box(98 + i * 148, 293, 142, 14, EDGE);
            box(98 + i * 148, 293, 142 * clamp(p * 3 - i), 14, colors[i]);
        }
    }

    private void roll(double p) {
        int tile = Math.min(10, (int) Math.floor(p * 11));
        double over = tile < 10 ? smooth((p * 11 - tile - 0.35) / 0.65) : 0;
        double[] deep = {10.4, 6.9, 11.2, 6.9};
        for (int i = 0; i < 11; i++) {
            double x = 37 + i * 51.5;
            box(x, 285, 51.5, 32, EDGE);
            if (i > tile) {
                box(x + 0.6, 285.6, 50.3, 30.8, 0xFF242834);
                continue;
            }
            box(x + 0.6, 285.6, 50.3, 30.8, PINK);
            for (int k = 0; k < 4; k++) {
                box(x + 0.6 + k * 12.575, 285.6, 12.575, deep[k], GRASS);
            }
            box(x + 0.6, 285.6, 50.3, 3.4, GREEN);
        }
        double x = 37 + (tile + 1) * 51.5;
        double y = 285;
        double c = Math.cos(over * Math.PI / 2) * 51.5;
        double s = Math.sin(over * Math.PI / 2) * 51.5;
        double[][] corners = {{x - c + s, y - s - c}, {x + s, y - c}, {x, y}, {x - c, y - s}};
        double[] a = corners[tile % 4];
        double[] b = corners[(tile + 1) % 4];
        double[] d = corners[(tile + 3) % 4];
        part(Part.FRONT, a[0], a[1], b[0] - a[0], b[1] - a[1], d[0] - a[0], d[1] - a[1], WHITE);
        title(70, 1.5);
        percent(133, p);
    }

    private void pixels(double t, double p) {
        double size = 5.08;
        double x0 = 320 - 20 * size;
        double y0 = 108.5 - 63 / 128.0 * 40 * size;
        for (int row = 0; row < 40; row++) {
            int run = 0; // those side by side that have the same color are one box
            int color = 0;
            for (int col = 0; col <= 40; col++) {
                int shade = col < 40 ? logoColor((col + 0.5) * 3.2, (row + 0.5) * 3.2) : 0;
                int n = row * 40 + col;
                double there = shade == 0 ? 0 : clamp((p - (0.03 + 0.45 * (1 - row / 40.0) + 0.24 * chance(n))) / 0.26);
                if (run > 0 && (there < 1 || shade != color)) {
                    box(x0 + (col - run) * size, y0 + row * size, run * size, size, color);
                    run = 0;
                }
                if (there >= 1) {
                    run++;
                    color = shade;
                } else if (there > 0) {
                    double away = (1 - there) * (1 - there);
                    double way = chance(n + 5000) * 2 * Math.PI + away * 1.2;
                    double far = away * (100 + 300 * chance(n + 9000));
                    double w = size * (0.55 + 0.45 * there);
                    double x = x0 + (col + 0.5) * size + far * Math.cos(way);
                    double y = y0 + (row + 0.5) * size + far * 0.8 * Math.sin(way) + 2 * away * Math.sin(t * 4 + n);
                    box(x - w / 2, y - w / 2, w, w, fade(shade, there * 2.5));
                }
            }
        }
        title(220, 1);
        percent(271, p);
    }

    private void spin(double t, double p) {
        double up = Math.sin(t * Math.PI);
        shadow(320, 171, 61 + up, 19, 1);
        solid(320, 73.5 - 3 * up, 41, 51.5, t * Math.PI, Part.SIDE, Lid.MARK, false, 8.5);
        title(197, 1);
        percent(245, p);
        for (int i = 0; i < 20; i++) {
            double x = 120.3 + i * 19.9;
            double full = clamp(p * 20 - i);
            box(x, 290.7, 17.6, 14, BLACK);
            box(x + 1.8, 292.5, 14, 10.4, EMPTY);
            box(x + 1.8, 292.5, 14 * full, 7, GREEN);
            box(x + 1.8, 299.5, 14 * full, 3.4, GRASS);
        }
    }

    private void ring(double t, double p) {
        logo(Part.LOGO, 320, 126, 0.973 * (1 + 0.02 * Math.sin(t * Math.PI)));
        double head = p * 28;
        for (int turn = 0; turn < 2; turn++) { // those at the head are larger, and lie on top
            for (int i = 0; i < 28; i++) {
                double near = clamp(1 - Math.abs(i + 0.5 - head) / 1.8) * clamp((1 - p) * 20);
                if (near > 0 == (turn == 1)) {
                    double way = i * 2 * Math.PI / 28 - Math.PI / 2;
                    int color = i < head ? mix(PINK, GREEN, i / 28.0) : 0xFF343844;
                    square(320 + 95.5 * Math.cos(way), 126.5 + 95.5 * Math.sin(way), 14.5 * (1 + 0.45 * near), way, mix(color, 0xFFD8D8D8, 0.75 * near));
                }
            }
        }
        title(248, 1);
        percent(293, p);
    }

    private void wave(double t, double p) {
        for (int i = 0; i < 9; i++) {
            double d = mod(i - (9 * mod(t, 1) - 2.5) + 4.5, 9) - 4.5;
            double high = Math.max(0, Math.cos(Math.PI * d / 5));
            double x = 74.7 + i * 61.33;
            shadow(x, 165.5, 26 - 7 * high, 7.5 - 1.5 * high, 1);
            double lit = clamp(p * 9 - i);
            if (lit < 1) {
                logo(Part.DIM, x, 140.8 - 50 * high, 0.43);
            }
            if (lit > 0) {
                logo(Part.LOGO, x, 140.8 - 50 * high, 0.43, fade(WHITE, lit), 1, 1);
            }
        }
        title(211, 1);
        percent(262, p);
    }

    private void mine(double t, double p, double done) {
        shadow(320, 179.5, 78, 22.5, 1);
        int[] colors = {GRASS, ROSE, PINK, GREEN, WINE};
        if (done <= 0) {
            double since = mod(t, 0.333);
            double x = 320 + 1.6 * clamp(1 - since / 0.12) * Math.sin(t * 90);
            double y = 110.5;
            logo(Part.LOGO, x, y, 1.163);
            cracks(x, y, 1.163, p);
            for (int i = 0; i < 5; i++) { // what each hit breaks off
                int n = (int) Math.floor(t / 0.333) * 5 + i;
                double fx = x + (chance(n) - 0.5) * 70 + (chance(n + 700) - 0.5) * 160 * since;
                double fy = y + (chance(n + 300) - 0.2) * 40 - 50 * since + 330 * since * since;
                box(fx, fy, 5.5, 5.5, fade(colors[i], (0.333 - since) * 8));
            }
        } else {
            int[] order = {GREEN, PINK, GRASS, WINE, ROSE};
            for (int i = 0; i < 90; i++) {
                double a = chance(i) - 0.5;
                double b = chance(i + 100) - 0.5;
                double x = 320 + 80 * a + (a * 330 + 40 * (chance(i + 200) - 0.5)) * done;
                double y = 105 + 85 * b + (b * 190 - 75) * done + 210 * done * done;
                double size = 9 + 11 * chance(i + 300);
                square(x, y, size * (1 - 0.4 * clamp(done)), chance(i + 400) * 6 + done * 6 * (chance(i + 500) - 0.5), order[i % 5]);
            }
        }
        title(215, 1);
        percent(267, p);
    }

    /** Dots in a grid on each side that wander away from its middle. */
    private void cracks(double x, double y, double scale, double p) {
        double a = 40 * scale / 16;
        double b = 22 * scale / 16;
        double c = 50 * scale / 20;
        for (int side = 0; side < 3; side++) {
            for (int arm = 0; arm < 5; arm++) {
                int col = 8;
                int row = 9;
                double way = arm * 2 * Math.PI / 5 + chance(side * 10 + arm);
                double cos = Math.cos(way);
                for (int i = 0; i < 12 && i + arm * 0.7 <= p * 14 - 0.5; i++) {
                    if (side == 0) {
                        slanted(x + (col - 16) * a, y - 3 * scale + (col - 16) * b + row * c, a, b, 0, c, 0xE0120810);
                    } else if (side == 1) {
                        slanted(x + col * a, y - 3 * scale - col * b + row * c, a, -b, 0, c, 0xE0120810);
                    } else if (row < 16) {
                        slanted(x + (col - row) * a, y - 47 * scale + (col + row) * b, a, b, -a, b, 0xD010281C);
                    }
                    if (chance(side * 1000 + arm * 100 + i) < 0.25 + 0.5 * cos * cos) {
                        col += cos > 0 ? 1 : -1;
                    } else {
                        row += Math.sin(way) > 0 ? 1 : -1;
                    }
                    if (col < 0 || col >= 16 || row < 0 || row >= 20) {
                        break;
                    }
                }
            }
        }
        part(Part.MARK, x - 9 * scale, y - 34 * scale, 18 * scale, 0, 0, 18 * scale, WHITE);
    }

    private void day(double t, double p) {
        double now = mod(t, 4);
        double night = now < 0.3 ? 1 - smooth((now + 0.3) / 0.6) : now < 3 ? smooth((now - 1.7) / 0.6) : 1 - smooth((now - 3.7) / 0.6);
        double wide = right - left;
        box(left, top, wide, 240 - top, mix(0xFF68AAE4, 0xFF101128, night));
        double dusk = 1 - Math.abs(2 * night - 1);
        if (dusk > 0) {
            for (int i = 0; i < 5; i++) {
                box(left, 134 + i * 22, wide, i < 4 ? 22 : 18, fade(0xFFFF7078, dusk * (i + 1) * 0.118));
            }
        }
        for (int i = 0; i < 70; i++) {
            double size = 1.2 + Math.floor(chance(i + 2000) * 2.6);
            int color = fade(0xFFF0F0F0, night * night * (0.75 + 0.25 * Math.sin(t * 3 + i)));
            if (color >>> 24 != 0) {
                box(left + chance(i) * wide, top + chance(i + 1000) * (236 - top), size, size, color);
            }
        }
        for (int i = 0; i < 2; i++) {
            double way = mod(t - 2 * i, 4) / 2 * Math.PI;
            if (way < Math.PI + 0.2 || way > 2 * Math.PI - 0.2) {
                double x = 320 - 250 * Math.cos(way);
                double y = 251 - 207 * Math.sin(way);
                box(x - 20, y - 20, 40, 40, i == 0 ? 0xFFFFDD57 : 0xFFD9E6E5);
                box(x - 12, y - 12, 24, 24, i == 0 ? 0xFFFFEC90 : 0xFFB5BDCA);
            }
        }
        box(left, 240, wide, bottom - 240, mix(PINK, 0xFF5D1038, night));
        int grass = mix(GRASS, 0xFF1F4A32, night);
        double[] deep = {11, 7, 15.5, 8};
        for (int i = (int) Math.floor(left / 26.67); i < (int) Math.ceil(right / 26.67); i++) {
            double begin = Math.max(left, i * 26.67);
            box(begin, 247, Math.min(right, (i + 1) * 26.67) - begin, deep[Math.floorMod(i, 4)], grass);
        }
        box(left, 240, wide, 7, mix(GREEN, 0xFF285C3C, night));
        logo(Part.LOGO, 320, 196, 1.125);
        title(277, 1);
        box(186.5, 315, 267, 10.7, EDGE);
        box(186.5, 315, 267 * p, 10.7, WHITE);
    }
}
