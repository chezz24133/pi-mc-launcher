package dev.piclient;

import java.util.Locale;

/** Prints what each animation draws, for tests/unit/test_loading_art.py. */
public final class LoadingArtCheck {
    public static void main(String[] args) {
        StringBuilder out = new StringBuilder();
        for (LoadingArt.Style style : LoadingArt.Style.values()) {
            out.append("style ").append(style.name().toLowerCase(Locale.ROOT)).append('|').append(style.title).append('|').append(style.about).append('\n');
            for (int i = 0; i < 24; i++) {
                double t = i * 0.2137;
                out.append("at ").append(i).append('\n');
                LoadingArt.Quad quad = (u, v, w, h, x, y, ux, uy, vx, vy, color) -> out.append(String.format(Locale.ROOT,
                        "%d %d %d %d %.4f %.4f %.4f %.4f %.4f %.4f %d%n", u, v, w, h, x, y, ux, uy, vx, vy, color & 0xFFFFFFFFL));
                new LoadingArt(quad, -50, -10, 690, 370).draw(style, t, Math.min(1, t / 3.3), Math.max(0, t - 3.3));
            }
        }
        System.out.print(out);
    }
}
