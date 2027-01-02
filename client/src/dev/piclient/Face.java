package dev.piclient;

import java.util.Arrays;
import java.util.regex.Pattern;

/**
 * Where eyes, brows and mouth are on the 8x8 pixels in front of a player's head, and how they move. Found in the skin, or
 * made in the face editor. Knows nothing about the game, so tests/java/dev/piclient/LobbyCheck.java can try it out alone.
 */
public final class Face {
    static final int SIZE = 8;
    static final int USUAL = 4;
    static final int HIGHEST = 12;
    static final char NONE = '.';
    static final char EYE = 'e';
    static final char BROW = 'b';
    static final char MOUTH = 'm';
    /** The same as in server/friends_server.py. */
    private static final Pattern TEXT = Pattern.compile("1[.ebm]{64}[0-9a-f]{18}[0-2]{3}[0-9a-c]?");

    /** Whole pixels: from x1, y1 up to but not including x2, y2. */
    record Box(int x1, int y1, int x2, int y2) {
        int w() {
            return x2 - x1;
        }

        int h() {
            return y2 - y1;
        }
    }

    final char[] marks = new char[SIZE * SIZE];
    int lid = 0xC09070;
    int brow = 0x402A1C;
    int mouth = 0x5A1E1E;
    /** From 0 to 2: still, usual, a lot. For the mouth: small, usual, big. */
    int brows = 1;
    int blinks = 1;
    int talk = 1;
    /** Where the brows are, in quarters of a pixel. From 0 to HIGHEST, and more is higher. */
    int height = USUAL;

    Face() {
        Arrays.fill(marks, NONE);
    }

    Face copy() {
        return read(text());
    }

    char at(int x, int y) {
        return marks[y * SIZE + x];
    }

    void mark(int x, int y, char what) {
        marks[y * SIZE + x] = what;
    }

    String text() {
        return "1" + new String(marks) + String.format("%06x%06x%06x", lid & 0xFFFFFF, brow & 0xFFFFFF, mouth & 0xFFFFFF) + brows + blinks + talk + Integer.toHexString(height);
    }

    /** null: that is no face. */
    static Face read(String text) {
        if (text == null || !TEXT.matcher(text).matches()) {
            return null;
        }
        Face face = new Face();
        text.getChars(1, 65, face.marks, 0);
        face.lid = Integer.parseInt(text.substring(65, 71), 16);
        face.brow = Integer.parseInt(text.substring(71, 77), 16);
        face.mouth = Integer.parseInt(text.substring(77, 83), 16);
        face.brows = text.charAt(83) - '0';
        face.blinks = text.charAt(84) - '0';
        face.talk = text.charAt(85) - '0';
        face.height = text.length() > 86 ? Character.digit(text.charAt(86), 16) : USUAL;
        return face;
    }

    /** The marked pixels between two columns, or null. */
    Box box(char what, int from, int to) {
        int x1 = SIZE;
        int y1 = SIZE;
        int x2 = 0;
        int y2 = 0;
        for (int y = 0; y < SIZE; y++) {
            for (int x = from; x < to; x++) {
                if (at(x, y) == what) {
                    x1 = Math.min(x1, x);
                    y1 = Math.min(y1, y);
                    x2 = Math.max(x2, x + 1);
                    y2 = Math.max(y2, y + 1);
                }
            }
        }
        return x2 == 0 ? null : new Box(x1, y1, x2, y2);
    }

    /** Left and right. Someone with a single eye that crosses the middle gets one box for it. */
    Box[] pair(char what) {
        boolean crosses = false;
        for (int y = 0; y < SIZE; y++) {
            crosses |= at(3, y) == what && at(4, y) == what;
        }
        return crosses ? new Box[] {box(what, 0, SIZE)} : new Box[] {box(what, 0, SIZE / 2), box(what, SIZE / 2, SIZE)};
    }

    /** Works out a face from the colors of the skin, 0xRRGGBB, row by row. */
    static Face find(int[] skin) {
        Face face = new Face();
        int tone = tone(skin);
        double best = 60;
        int row = 4;
        boolean seen = false;
        for (int y = 2; y <= 5; y++) {
            double side = Math.min(most(skin, tone, y, 0, 3), most(skin, tone, y, 5, 8));
            double even = Math.abs(far(skin[y * SIZE + 1], skin[y * SIZE + 6])) + Math.abs(far(skin[y * SIZE + 2], skin[y * SIZE + 5]));
            double score = side - even * 0.5 - Math.min(far(skin[y * SIZE + 3], tone), far(skin[y * SIZE + 4], tone)) * 0.5 + (y == 4 ? 25 : y == 3 ? 10 : 0);
            if (score > best) {
                best = score;
                row = y;
                seen = true;
            }
        }
        for (int x = 0; x < 4; x++) {
            boolean eye = seen ? x > 0 && Math.max(far(skin[row * SIZE + x], tone), far(skin[row * SIZE + 7 - x], tone)) > 45 && x < 3 : x == 1 || x == 2;
            if (eye) {
                face.mark(x, row, EYE);
                face.mark(7 - x, row, EYE);
            }
        }
        if (face.box(EYE, 0, SIZE) == null) { // the marks were only at the edge, where hair is
            for (int x : new int[] {1, 2, 5, 6}) {
                face.mark(x, row, EYE);
            }
        }
        int lips = Math.min(row + 2, 7);
        // Two rows below the eyes is where most skins have it, also those with a darker beard under it
        double dark = Math.min(far(skin[lips * SIZE + 3], tone), far(skin[lips * SIZE + 4], tone));
        dark = dark > 30 ? 999 : dark;
        for (int y = row + 1; y < SIZE; y++) {
            double here = Math.min(far(skin[y * SIZE + 3], tone), far(skin[y * SIZE + 4], tone));
            if (here > dark + 1) {
                dark = here;
                lips = y;
            }
        }
        face.mark(3, lips, MOUTH);
        face.mark(4, lips, MOUTH);
        face.lid = shade(tone, 0.88);
        int hair = skin[3];
        face.brow = far(hair, tone) > 60 ? shade(hair, 0.75) : shade(tone, 0.45);
        return face;
    }

    /** The color most of the face has: the one that is closest to all others. Eyes, hair and beard are fewer pixels. */
    private static int tone(int[] skin) {
        int best = skin[3 * SIZE + 3];
        double least = Double.MAX_VALUE;
        int[] places = {27, 28, 34, 35, 36, 37, 42, 43, 44, 45, 33, 38, 41, 46, 50, 53};
        for (int i : places) {
            double sum = 0;
            for (int j : places) {
                sum += Math.min(120, far(skin[i], skin[j]));
            }
            if (sum < least) {
                least = sum;
                best = skin[i];
            }
        }
        return best;
    }

    private static double most(int[] skin, int tone, int y, int from, int to) {
        double most = 0;
        for (int x = Math.max(1, from); x < Math.min(7, to); x++) {
            most = Math.max(most, far(skin[y * SIZE + x], tone));
        }
        return most;
    }

    static double far(int a, int b) {
        int r = (a >> 16 & 255) - (b >> 16 & 255);
        int g = (a >> 8 & 255) - (b >> 8 & 255);
        int c = (a & 255) - (b & 255);
        return Math.sqrt(r * r + g * g + c * c);
    }

    static int shade(int color, double by) {
        int r = (int) Math.min(255, (color >> 16 & 255) * by);
        int g = (int) Math.min(255, (color >> 8 & 255) * by);
        int b = (int) Math.min(255, (color & 255) * by);
        return r << 16 | g << 8 | b;
    }

    /** How a face looks right now. All from 0 to 1, except the brows: below 0 they go down. */
    public record Look(Face face, int[] skin, int[] hat, float closed, float raised, float open) {}

    /** Where a brow is drawn: its upper edge at the left and right end. It only gets into the eye if the player puts it there. */
    float[] brow(Box over, float y, float high, Box eye, float raised) {
        y -= (height - USUAL) / 4f;
        float room = eye == null ? 0.3f : Math.max(0, eye.y1() - (y + high));
        float up = raised * 0.85f;
        float inner = raised * 0.3f; // goes up a bit more, or down for a stern look
        boolean whole = over.w() > 4;
        boolean left = over.x1() < SIZE / 2;
        float a = Math.max(-room, up + (whole || left ? 0 : inner));
        float b = Math.max(-room, up + (whole || !left ? 0 : inner));
        return new float[] {Math.clamp(y - a, 0, SIZE - high), Math.clamp(y - b, 0, SIZE - high)};
    }

    /** Moves one face. */
    static final class Mood {
        private final java.util.Random random;
        private double nextBlink;
        private double blinkAt = -9;
        private boolean twice;
        private double loud;
        private double open;
        private double raised;
        private double wanted;
        private double nextBrow;
        private double last = Double.NaN;

        Mood(long seed) {
            random = new java.util.Random(seed);
        }

        /** loudness: how loud this one talks right now, from 0 to 1. now: seconds. */
        Look look(Face face, int[] skin, int[] hat, double loudness, double now) {
            double step = Double.isNaN(last) ? 0 : Math.clamp(now - last, 0, 0.1);
            if (Double.isNaN(last) || now - last > 5) {
                nextBlink = now + 1 + 3 * random.nextDouble();
            }
            last = now;
            // The mouth: opens fast, closes a bit slower, and trembles with the syllables, as loudness only comes 25 times a second
            double syllable = 0.72 + 0.28 * Math.sin(now * 23) * Math.sin(now * 7.3 + 1);
            double to = loudness * syllable;
            open += (to - open) * (1 - Math.exp(-step * (to > open ? 30 : 16)));
            // Brows go up when someone starts to talk or gets louder, and now and then while talking
            boolean starts = loudness > loud + 0.18;
            loud += (loudness - loud) * (1 - Math.exp(-step * 4));
            if (starts || now > nextBrow) {
                boolean talks = loudness > 0.05;
                wanted = starts ? 0.7 + 0.3 * random.nextDouble() : talks ? random.nextDouble() * 1.3 - 0.4 : random.nextInt(4) == 0 ? 0.5 : 0;
                nextBrow = now + (talks ? 0.35 + 0.8 * random.nextDouble() : 1.5 + 3 * random.nextDouble());
            }
            raised += (wanted - raised) * (1 - Math.exp(-step * 14));
            double pause = face.blinks == 2 ? 1.6 : 3.6;
            if (now >= nextBlink) {
                blinkAt = now;
                twice = !twice && random.nextInt(5) == 0;
                nextBlink = now + (twice ? 0.28 : pause * (0.5 + random.nextDouble()));
            }
            double since = now - blinkAt;
            double closed = since < 0.06 ? since / 0.06 : since < 0.1 ? 1 : since < 0.2 ? (0.2 - since) / 0.1 : 0;
            return new Look(face, skin, hat, face.blinks == 0 ? 0 : (float) closed, (float) (raised * face.brows),
                    (float) Math.min(1, open * (0.65 + 0.35 * face.talk)));
        }
    }
}
