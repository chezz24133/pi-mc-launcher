package dev.piclient;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.mojang.blaze3d.platform.NativeImage;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.resources.ResourceManager;

/** Minecraft's own letters, to write into a picture that is not on the screen. */
final class Letters {
    private static final int SPACE = 4;

    /** One bit for each pixel of a row, the left one first. top: the row of the line it starts in. */
    private record Letter(long[] rows, int width, int top) {}

    private final Map<Integer, Letter> letters = new HashMap<>();

    static Letters read(ResourceManager files) throws IOException {
        Letters all = new Letters();
        JsonObject list;
        try (BufferedReader text = files.openAsReader(Identifier.withDefaultNamespace("font/include/default.json"))) {
            list = JsonParser.parseReader(text).getAsJsonObject();
        }
        for (JsonElement element : list.getAsJsonArray("providers")) {
            JsonObject provider = element.getAsJsonObject();
            if (!provider.get("type").getAsString().equals("bitmap")) {
                continue;
            }
            List<int[]> chars = new ArrayList<>();
            JsonArray rows = provider.getAsJsonArray("chars");
            rows.forEach(row -> chars.add(row.getAsString().codePoints().toArray()));
            int height = provider.has("height") ? provider.get("height").getAsInt() : 8;
            Identifier file = Identifier.parse(provider.get("file").getAsString()).withPrefix("textures/");
            try (InputStream in = files.open(file); NativeImage image = NativeImage.read(in)) {
                all.add(image.getPixels(), image.getWidth(), image.getHeight(), chars, height, 7 - provider.get("ascent").getAsInt());
            }
        }
        return all;
    }

    /** Resource packs can have finer letters. Of those only some pixels are taken. */
    void add(int[] pixels, int imageW, int imageH, List<int[]> chars, int height, int top) {
        int cellH = imageH / chars.size();
        int step = Math.max(1, cellH / height);
        for (int row = 0; row < chars.size(); row++) {
            int[] line = chars.get(row);
            int cellW = imageW / line.length;
            for (int column = 0; column < line.length; column++) {
                if (line[column] == 0 || line[column] == ' ') {
                    continue;
                }
                long[] bits = new long[Math.min(height, cellH / step)];
                int width = 0;
                for (int y = 0; y < bits.length; y++) {
                    for (int x = 0; x < Math.min(64, cellW / step); x++) {
                        if (pixels[(row * cellH + y * step) * imageW + column * cellW + x * step] >>> 24 > 127) {
                            bits[y] |= 1L << x;
                            width = Math.max(width, x + 1);
                        }
                    }
                }
                letters.putIfAbsent(line[column], new Letter(bits, width, top));
            }
        }
    }

    private Letter letter(int c) {
        Letter found = letters.get(c);
        return found != null ? found : letters.get((int) '?');
    }

    int width(String text) {
        return Math.max(0, text.codePoints().map(c -> c == ' ' || letter(c) == null ? SPACE : letter(c).width + 1).sum() - 1);
    }

    void write(int[] picture, int w, int h, String text, int x, int y, int size, int color) {
        for (int c : text.codePoints().toArray()) {
            Letter letter = c == ' ' ? null : letter(c);
            if (letter == null) {
                x += SPACE * size;
                continue;
            }
            for (int row = 0; row < letter.rows.length * size; row++) {
                int atY = y + letter.top * size + row;
                for (int column = 0; column < letter.width * size; column++) {
                    int atX = x + column;
                    if ((letter.rows[row / size] >> column / size & 1) != 0 && atX >= 0 && atX < w && atY >= 0 && atY < h) {
                        picture[atY * w + atX] = color;
                    }
                }
            }
            x += (letter.width + 1) * size;
        }
    }
}
