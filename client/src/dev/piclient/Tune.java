package dev.piclient;

import java.util.function.BiConsumer;

/**
 * A short piece of music for Minecraft's note blocks. All of them were written for Pi Client.
 *
 * step: game ticks for one letter, and 4 letters are a beat. melody: 1 to 9 and a to f are the notes of the scale, a dot is
 * a pause. chords: one note of the scale for every 8 letters. bass: x plays the chord's lowest note, o the one above it.
 * drums: k kick, s snare, h hat, b kick and hat, c snare and hat. Each line repeats on its own.
 */
record Tune(int step, String voice, int key, boolean sad, String melody, String chords, String bass, String drums) {
    private static final int[] HAPPY = {0, 2, 4, 5, 7, 9, 11};
    private static final int[] SAD = {0, 2, 3, 5, 7, 8, 10};
    static final Tune SILENT = new Tune(4, "harp", 0, false, ".", "1", ".", ".");

    /** Only drums or a few notes, for short emotes. */
    static Tune sound(int step, String voice, int key, String melody, String drums) {
        return new Tune(step, voice, key, false, melody, "1", ".", drums);
    }

    int beatTicks() {
        return step * 4;
    }

    /** Hands out the notes for this tick: the name of the note block's sound, and how high from 0 to 24. */
    void play(int tick, boolean again, BiConsumer<String, Integer> out) {
        int at = tick / step;
        if (tick % step != 0 || !again && at >= Math.max(melody.length(), drums.length())) {
            return;
        }
        int note = Character.digit(letter(melody, at, again), 16);
        if (note > 0) {
            out.accept(voice, scale(note));
        }
        int chord = Character.digit(chords.charAt(at / 8 % chords.length()), 16);
        switch (letter(bass, at, again)) {
            case 'x' -> out.accept("bass", low(chord));
            case 'o' -> out.accept("bass", low(chord + 4));
            default -> { }
        }
        char drum = letter(drums, at, again);
        if (drum == 'k' || drum == 'b') {
            out.accept("basedrum", 6);
        }
        if (drum == 's' || drum == 'c') {
            out.accept("snare", 12);
        }
        if (drum == 'h' || drum == 'b' || drum == 'c') {
            out.accept("hat", 18);
        }
    }

    private static char letter(String line, int at, boolean again) {
        return again || at < line.length() ? line.charAt(at % line.length()) : '.';
    }

    private int scale(int note) {
        int value = key + (note - 1) / 7 * 12 + (sad ? SAD : HAPPY)[(note - 1) % 7];
        return value > 24 ? value - 12 : value;
    }

    private int low(int note) {
        return scale(note) % 12 + (scale(note) % 12 < 5 ? 12 : 0);
    }
}
