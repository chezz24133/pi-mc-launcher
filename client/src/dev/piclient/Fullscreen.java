package dev.piclient;

/**
 * Exclusive fullscreen that Discord's overlay can lie on. The screen keeps its own mode and the window fills it;
 * the game draws in the chosen resolution, and that picture is stretched over the window.
 * Only on when the launcher starts the game for the overlay.
 */
public final class Fullscreen {
    public static final boolean ON = Boolean.getBoolean("piclient.overlay");
    public static final int SMOOTH = 0x2601; // GL_LINEAR
    /** The resolution to draw in. */
    public static int width, height;
    /** The real size of the window, where the game itself doesn't tell it. */
    public static int windowWidth, windowHeight;
    /** The picture that goes to the window, and the window, while that happens. */
    private static int fromWidth, fromHeight, toWidth, toHeight;

    private Fullscreen() {}

    public static void choose(int w, int h) {
        if (w != width || h != height) {
            System.out.println("(Pi Client) Fullscreen in " + w + "x" + h + ", stretched over the screen for Discord's overlay");
        }
        width = w;
        height = h;
    }

    public static void present(int fromW, int fromH, int toW, int toH) {
        fromWidth = fromW;
        fromHeight = fromH;
        toWidth = toW;
        toHeight = toH;
    }

    private static boolean stretch() {
        return ON && toWidth > 0 && toHeight > 0 && (fromWidth != toWidth || fromHeight != toHeight);
    }

    public static int fromWidth(int usual) {
        return stretch() ? fromWidth : usual;
    }

    public static int fromHeight(int usual) {
        return stretch() ? fromHeight : usual;
    }

    public static int toWidth(int usual) {
        return stretch() ? toWidth : usual;
    }

    public static int toHeight(int usual) {
        return stretch() ? toHeight : usual;
    }

    public static int bottom(int usual) {
        return stretch() ? 0 : usual;
    }

    public static int filter(int usual, int smooth) {
        return stretch() ? smooth : usual;
    }
}
