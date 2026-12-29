package dev.piclient;

/** Your own crosshair instead of the one from Minecraft. */
public final class Crosshair {
    static final String[] SHAPES = {"Cross", "Gap", "Dot", "Square", "T"};
    static final String[] COLOR_NAMES = {"Theme", "White", "Green", "Red", "Yellow"};
    private static final int[] COLORS = {0, 0xFFFFFFFF, 0xFF4BFF5A, 0xFFFF4040, 0xFFFFE94A};
    static final int[] SIZES = {3, 4, 6, 8};

    private Crosshair() {}

    /** Around the pixel in the middle, the same one Minecraft uses. */
    public static void draw(Canvas g) {
        draw(g, (g.width() - 15) / 2 + 7, (g.height() - 15) / 2 + 7);
    }

    static void draw(Canvas g, int x, int y) {
        for (int edge = 1; edge >= 0; edge--) { // first a dark edge, so it shows on snow as well
            int color = edge == 1 ? 0x90000000 : Settings.crosshairColor == 0 ? Settings.theme.accent() : COLORS[Settings.crosshairColor];
            int size = Settings.crosshairSize;
            switch (Settings.crosshairShape) {
                case 0 -> {
                    box(g, x - size, y, x + size, y, edge, color);
                    box(g, x, y - size, x, y - 1 - 2 * edge, edge, color); // not twice over the same pixels
                    box(g, x, y + 1 + 2 * edge, x, y + size, edge, color);
                }
                case 1 -> {
                    box(g, x - size - 1, y, x - 3, y, edge, color);
                    box(g, x + 3, y, x + size + 1, y, edge, color);
                    box(g, x, y - size - 1, x, y - 3, edge, color);
                    box(g, x, y + 3, x, y + size + 1, edge, color);
                }
                case 2 -> box(g, x - size / 4, y - size / 4, x + size / 4, y + size / 4, edge, color);
                case 3 -> {
                    if (edge == 0) {
                        g.outline(x - size, y - size, 2 * size + 1, 2 * size + 1, color);
                        g.fill(x, y, x + 1, y + 1, color);
                    }
                }
                default -> {
                    box(g, x - size, y, x + size, y, edge, color);
                    box(g, x, y + 1 + 2 * edge, x, y + size, edge, color);
                }
            }
        }
    }

    /** From one pixel to another, with both included. */
    private static void box(Canvas g, int x1, int y1, int x2, int y2, int edge, int color) {
        g.fill(x1 - edge, y1 - edge, x2 + 1 + edge, y2 + 1 + edge, color);
    }
}
