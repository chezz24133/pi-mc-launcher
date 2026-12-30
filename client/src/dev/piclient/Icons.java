package dev.piclient;

import java.util.ArrayList;
import java.util.List;

/** Small pictures out of pixels, in any color. */
enum Icons {
    PLAY(
            "##.......",
            "####.....",
            "######...",
            "########.",
            "#########",
            "########.",
            "######...",
            "####.....",
            "##......."),
    PAUSE(
            "###...###",
            "###...###",
            "###...###",
            "###...###",
            "###...###",
            "###...###",
            "###...###",
            "###...###",
            "###...###"),
    NEXT(
            "#.....##",
            "###...##",
            "#####.##",
            "########",
            "#####.##",
            "###...##",
            "#.....##"),
    PREVIOUS(
            "##.....#",
            "##...###",
            "##.#####",
            "########",
            "##.#####",
            "##...###",
            "##.....#"),
    MUTED(
            "...#.......",
            "..##.......",
            "####.#...#.",
            "####..#.#..",
            "####...#...",
            "####..#.#..",
            "####.#...#.",
            "..##.......",
            "...#......."),
    LOW(
            "...#.......",
            "..##.......",
            "####.......",
            "####.#.....",
            "####.#.....",
            "####.#.....",
            "####.......",
            "..##.......",
            "...#......."),
    MEDIUM(
            "...#.......",
            "..##.......",
            "####...#...",
            "####.#..#..",
            "####.#..#..",
            "####.#..#..",
            "####...#...",
            "..##.......",
            "...#......."),
    HIGH(
            "...#.....#.",
            "..##......#",
            "####...#..#",
            "####.#..#.#",
            "####.#..#.#",
            "####.#..#.#",
            "####...#..#",
            "..##......#",
            "...#.....#."),
    SHUFFLE(
            ".......#..",
            "##....###.",
            "..#..#.#..",
            "...##.....",
            "..#..#.#..",
            "##....###.",
            ".......#.."),
    REPEAT(
            "......#...",
            ".#######..",
            "#.....#..#",
            "#........#",
            "#..#.....#",
            "..#######.",
            "...#......"),
    REPEAT_ONE(
            "......#...",
            ".#######..",
            "#...#.#..#",
            "#..##....#",
            "#..##....#",
            "..#######.",
            "...##....."),
    PHONE(
            "######",
            "#....#",
            "#....#",
            "#....#",
            "#....#",
            "#....#",
            "######",
            "##..##",
            "######"),
    NOTE(
            "...######",
            "...######",
            "...#....#",
            "...#....#",
            "...#....#",
            "...#....#",
            ".###..###",
            "####.####",
            ".##...##.");

    final int w;
    final int h;
    /** {x, y, end of x} of each row of pixels, which takes far fewer rectangles than pixels. */
    private final List<int[]> runs = new ArrayList<>();

    Icons(String... rows) {
        w = rows[0].length();
        h = rows.length;
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                int from = x;
                while (x < w && rows[y].charAt(x) == '#') {
                    x++;
                }
                if (x > from) {
                    runs.add(new int[] {from, y, x});
                }
            }
        }
    }

    static Icons volume(float volume) {
        return volume <= 0 ? MUTED : volume < 0.34f ? LOW : volume < 0.67f ? MEDIUM : HIGH;
    }

    void draw(Canvas g, int x, int y, int color) {
        for (int[] run : runs) {
            g.fill(x + run[0], y + run[1], x + run[2], y + run[1] + 1, color);
        }
    }

    void drawIn(Canvas g, int x, int y, int w, int h, int color) {
        draw(g, x + (w - this.w) / 2, y + (h - this.h) / 2, color);
    }

    /** A battery that is as full as the real one. */
    static void battery(Canvas g, int x, int y, int percent, boolean charging, int color) {
        g.outline(x, y, 15, 8, color);
        g.fill(x + 15, y + 2, x + 16, y + 6, color);
        int full = Math.clamp(Math.round(percent * 11 / 100f), 1, 11);
        g.fill(x + 2, y + 2, x + 2 + full, y + 6, charging ? 0xFF5FCB64 : percent <= 15 ? 0xFFFF5555 : color);
    }
}
