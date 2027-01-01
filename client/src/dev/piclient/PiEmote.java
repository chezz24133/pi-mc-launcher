package dev.piclient;

import com.google.gson.JsonArray;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParseException;
import com.google.gson.JsonParser;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.EnumMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * An emote that someone made: a .piemote file, and maybe a sound. docs/piemote.md explains the file to its authors. It can
 * also come from another player, so everything in it is checked. Knows nothing about the game, see tests/PiEmoteCheck.java.
 */
final class PiEmote {
    static final int RATE = 32_000;
    static final int PACKET = 640; // samples
    static final int PIECE = Adpcm.HEAD + PACKET / 2; // bytes of sound for that many
    static final int LONGEST_SOUND = 30; // seconds
    static final int MOST_TEXT = 1 << 16;
    static final int MOST = 8 + MOST_TEXT + LONGEST_SOUND * RATE / PACKET * PIECE; // has to match EMOTE_FILE in friends_server.py
    static final int LONGEST_NAME = 20;
    private static final int MAGIC = 0x50494531; // PIE1
    private static final int MOST_FRAMES = 400;
    private static final Set<String> KEYS = Set.of("format", "name", "author", "comment", "loop", "length", "sound_start", "sound_length", "frames");
    private static final double LOUD = 4500; // louder sounds are turned down to this, on average
    private static final Pattern PLACE = Pattern.compile("line (\\d+) column \\d+");

    enum Part {
        BODY(3, 3600), HEAD(3, 3600), RIGHT_ARM(3, 3600), LEFT_ARM(3, 3600), RIGHT_LEG(2, 3600), LEFT_LEG(2, 3600),
        RIGHT_ELBOW(1, 150), LEFT_ELBOW(1, 150), RIGHT_KNEE(1, 150), LEFT_KNEE(1, 150),
        RIGHT_FINGERS(Hand.NUMBERS, 100), LEFT_FINGERS(Hand.NUMBERS, 100), HIPS(2, 10), UP(1, 48),
        SPIN(1, 36_000), FLIP(3, 36_000);

        final String key = name().toLowerCase(java.util.Locale.ROOT);
        final int numbers;
        final double most;

        Part(int numbers, double most) {
            this.numbers = numbers;
            this.most = most;
        }
    }

    private enum Ease { SMOOTH, LINEAR, JUMP }

    private record Key(double time, Ease ease, double[] to) {}

    /** What is wrong with the file, for its author. */
    static final class Problem extends Exception {
        Problem(String text) {
            super(text);
        }
    }

    final String name;
    final String author;
    final boolean loop;
    final double length; // seconds
    final double soundStart; // seconds of the sound file to leave out
    final double soundLength;
    final float gain;
    final byte[] text;
    final byte[] sound; // pieces of PIECE bytes, or none
    final String id;
    final Emote emote;
    private final Map<Part, List<Key>> tracks = new EnumMap<>(Part.class);

    private PiEmote(byte[] text, byte[] sound) throws Problem {
        this.text = text;
        this.sound = sound;
        if (text.length > MOST_TEXT) {
            throw new Problem("The file is too big, 64 KB at most");
        }
        JsonObject all = json(new String(text, StandardCharsets.UTF_8));
        for (String key : all.keySet()) {
            if (!KEYS.contains(key)) {
                throw new Problem("Unknown word \"" + shown(key) + "\"");
            }
        }
        if (all.has("format") && number(all.get("format"), "format", 1000) != 1) {
            throw new Problem("This needs a newer Pi Client");
        }
        name = words(all, "name", LONGEST_NAME);
        if (name.isEmpty()) {
            throw new Problem("It needs a \"name\"");
        }
        author = words(all, "author", 32);
        loop = yes(all, "loop");
        soundStart = all.has("sound_start") ? number(all.get("sound_start"), "sound_start", 600) : 0;
        soundLength = all.has("sound_length") ? number(all.get("sound_length"), "sound_length", LONGEST_SOUND) : LONGEST_SOUND;
        if (soundStart < 0 || soundLength < 0.1) {
            throw new Problem(soundStart < 0 ? "sound_start can't be below 0" : "sound_length has to be 0.1 at least");
        }
        List<JsonObject> frames = frames(all);
        double last = 0;
        for (int i = 0; i < frames.size(); i++) {
            last = read(frames.get(i), "Frame " + (i + 1) + ": ", i == 0 ? -1 : last);
        }
        length = all.has("length") ? number(all.get("length"), "length", 60) : last;
        if (length < 0.1 || length < last) {
            throw new Problem(length < last ? "The last frame is after the \"length\"" : "It has to take 0.1 seconds at least. Set a \"length\"");
        }
        gain = gain();
        id = id(pack());
        emote = new Emote(id, name, Emote.Kind.ADDED, loop ? 0 : (int) Math.ceil(length * 20), Tune.SILENT,
                (p, beat, part) -> pose(p, beat * Tune.SILENT.beatTicks() / 20));
    }

    static PiEmote read(byte[] text) throws Problem {
        return new PiEmote(text, new byte[0]);
    }

    /** sound: as {@link #pieces} made it. */
    PiEmote with(byte[] sound) throws Problem {
        return new PiEmote(text, sound);
    }

    // Reading

    private static JsonObject json(String text) throws Problem {
        try {
            JsonElement all = JsonParser.parseString(text.startsWith("\ufeff") ? text.substring(1) : text);
            if (all.isJsonObject()) {
                return all.getAsJsonObject();
            }
        } catch (JsonParseException e) {
            Matcher place = PLACE.matcher(String.valueOf(e.getMessage()));
            throw new Problem("A comma, quote or bracket is wrong" + (place.find() ? " near line " + place.group(1) : ""));
        }
        throw new Problem("The file has to start with { and end with }");
    }

    private static List<JsonObject> frames(JsonObject all) throws Problem {
        JsonElement found = all.get("frames");
        if (found == null || !found.isJsonArray() || found.getAsJsonArray().isEmpty()) {
            throw new Problem("It needs \"frames\": a list of poses in [ ]");
        }
        JsonArray list = found.getAsJsonArray();
        if (list.size() > MOST_FRAMES) {
            throw new Problem("Those are too many frames, " + MOST_FRAMES + " at most");
        }
        List<JsonObject> frames = new ArrayList<>();
        for (JsonElement one : list) {
            if (!one.isJsonObject()) {
                throw new Problem("Frame " + (frames.size() + 1) + " has to be in { }");
            }
            frames.add(one.getAsJsonObject());
        }
        return frames;
    }

    /** Returns its time. */
    private double read(JsonObject frame, String where, double after) throws Problem {
        if (!frame.has("time")) {
            throw new Problem(where + "it needs a \"time\"");
        }
        double time = number(frame.get("time"), where + "time", 60);
        if (time < 0 || time <= after) {
            throw new Problem(where + (time < 0 ? "the time can't be below 0" : "its time has to be later than that of the one before"));
        }
        Ease ease = Ease.SMOOTH;
        for (Map.Entry<String, JsonElement> entry : frame.entrySet()) {
            String key = entry.getKey();
            if (key.equals("ease")) {
                String word = entry.getValue().isJsonPrimitive() ? entry.getValue().getAsString() : "";
                ease = Arrays.stream(Ease.values()).filter(e -> e.name().equalsIgnoreCase(word)).findFirst()
                        .orElseThrow(() -> new Problem(where + "ease can be \"smooth\", \"linear\" or \"jump\""));
            }
        }
        for (Map.Entry<String, JsonElement> entry : frame.entrySet()) {
            String key = entry.getKey();
            if (Set.of("time", "ease", "comment").contains(key)) {
                continue;
            }
            Part part = Arrays.stream(Part.values()).filter(p -> p.key.equals(key)).findFirst()
                    .orElseThrow(() -> new Problem(where + "there is no \"" + shown(key) + "\""));
            tracks.computeIfAbsent(part, p -> new ArrayList<>()).add(new Key(time, ease, numbers(part, entry.getValue(), where + key)));
        }
        return time;
    }

    /** One number, or a list of them. Those left out are 0. */
    private static double[] numbers(Part part, JsonElement value, String where) throws Problem {
        List<JsonElement> list = value.isJsonArray() ? value.getAsJsonArray().asList() : List.of(value);
        if (list.size() > part.numbers) {
            throw new Problem(where + " has " + part.numbers + (part.numbers == 1 ? " number" : " numbers") + " at most");
        }
        double[] out = new double[part.numbers];
        if (part == Part.FLIP) {
            out[2] = 12; // around the hips
        }
        for (int i = 0; i < list.size(); i++) {
            out[i] = number(list.get(i), where, part == Part.FLIP && i == 2 ? 32 : part.most);
        }
        if (part == Part.RIGHT_FINGERS || part == Part.LEFT_FINGERS) {
            if (!value.isJsonArray()) {
                Arrays.fill(out, 0, 5, out[0]); // one number is for all five
            }
            if (list.size() < Hand.NUMBERS) {
                out[5] = 2;
            }
        }
        boolean turns = part != Part.HIPS && part != Part.UP;
        for (int i = 0; turns && i < (part == Part.FLIP ? 2 : out.length); i++) {
            out[i] = Math.toRadians(out[i]);
        }
        return out;
    }

    private static double number(JsonElement value, String where, double most) throws Problem {
        double number;
        try {
            number = value.isJsonPrimitive() && value.getAsJsonPrimitive().isNumber() ? value.getAsDouble() : Double.NaN;
        } catch (NumberFormatException e) { // lenient reading takes any word for a number at first
            number = Double.NaN;
        }
        if (!(Math.abs(number) <= most)) {
            throw new Problem(where + (Double.isFinite(number) ? " can't be more than " + (long) most : " has to be a number"));
        }
        return number;
    }

    private static boolean yes(JsonObject all, String key) throws Problem {
        JsonElement value = all.get(key);
        if (value != null && !(value.isJsonPrimitive() && value.getAsJsonPrimitive().isBoolean())) {
            throw new Problem("\"" + key + "\" has to be true or false");
        }
        return value != null && value.getAsBoolean();
    }

    private static String words(JsonObject all, String key, int most) throws Problem {
        JsonElement value = all.get(key);
        if (value == null) {
            return "";
        }
        if (!value.isJsonPrimitive() || !value.getAsJsonPrimitive().isString()) {
            throw new Problem("\"" + key + "\" has to be text in quotes");
        }
        String text = value.getAsString().replaceAll("[\\p{Cntrl}\\p{Cf}\\p{Co}\\p{Cs}\u00a7\u2028\u2029]", "").strip();
        if (text.length() > most) {
            throw new Problem("The " + key + " is too long, " + most + " letters at most");
        }
        return text;
    }

    private static String shown(String key) {
        String clean = key.replaceAll("[^\\w .-]", "?");
        return clean.length() > 20 ? clean.substring(0, 20) + "…" : clean;
    }

    // Moving

    void pose(Pose p, double seconds) {
        double t = loop ? seconds % length : Math.min(seconds, length);
        for (Map.Entry<Part, List<Key>> track : tracks.entrySet()) {
            double[] v = at(track.getValue(), t);
            switch (track.getKey()) {
                case BODY -> p.body(v[0], v[1], v[2]);
                case HEAD -> p.head(v[0], v[1], v[2]);
                case RIGHT_ARM -> p.right(v[0], v[1], v[2]);
                case LEFT_ARM -> p.left(v[0], v[1], v[2]);
                case RIGHT_LEG -> p.rightLeg(v[0], v[1]);
                case LEFT_LEG -> p.leftLeg(v[0], v[1]);
                case RIGHT_ELBOW -> p.bend(Pose.RIGHT_ARM, v[0]);
                case LEFT_ELBOW -> p.bend(Pose.LEFT_ARM, v[0]);
                case RIGHT_KNEE -> p.bend(Pose.RIGHT_LEG, v[0]);
                case LEFT_KNEE -> p.bend(Pose.LEFT_LEG, v[0]);
                case RIGHT_FINGERS -> p.rightHand(floats(v), 1);
                case LEFT_FINGERS -> p.leftHand(floats(v), 1);
                case HIPS -> p.hips(v[0], v[1]);
                case UP -> p.up(v[0]);
                case SPIN -> p.spin(v[0]);
                case FLIP -> p.tumble(v[0], v[1], v[2]);
            }
        }
    }

    private static float[] floats(double[] from) {
        float[] out = new float[from.length];
        for (int i = 0; i < out.length; i++) {
            out[i] = (float) from[i];
        }
        return out;
    }

    /** Between the frames that name this part. In a loop, the last one leads back to the first. */
    private double[] at(List<Key> keys, double t) {
        int next = 0;
        while (next < keys.size() && keys.get(next).time <= t) {
            next++;
        }
        Key first = keys.getFirst();
        Key last = keys.getLast();
        boolean around = loop && first.time + length - last.time > 1e-6;
        if (next == 0) {
            return around ? between(last, last.time - length, first, first.time, t) : first.to;
        }
        if (next == keys.size()) {
            return around ? between(last, last.time, first, first.time + length, t) : last.to;
        }
        Key from = keys.get(next - 1);
        Key to = keys.get(next);
        return between(from, from.time, to, to.time, t);
    }

    private static double[] between(Key from, double start, Key to, double end, double t) {
        double x = Math.clamp((t - start) / (end - start), 0, 1);
        double part = switch (to.ease) {
            case SMOOTH -> x * x * (3 - 2 * x);
            case LINEAR -> x;
            case JUMP -> x < 1 ? 0 : 1;
        };
        double[] out = new double[to.to.length];
        for (int i = 0; i < out.length; i++) {
            out[i] = from.to[i] + (to.to[i] - from.to[i]) * part;
        }
        return out;
    }

    // Sound

    /** samples: one side, 16 bits, {@link #RATE} of them a second. */
    static byte[] pieces(short[] samples) {
        int count = Math.min((samples.length + PACKET - 1) / PACKET, LONGEST_SOUND * RATE / PACKET);
        byte[] out = new byte[count * PIECE];
        Adpcm coder = new Adpcm();
        for (int i = 0; i < count; i++) {
            System.arraycopy(coder.encode(Arrays.copyOfRange(samples, i * PACKET, (i + 1) * PACKET)), 0, out, i * PIECE, PIECE);
        }
        return out;
    }

    /** So that nobody can shout at the others. */
    private float gain() {
        double sum = 0;
        int count = soundPieces();
        for (int i = 0; i < count; i++) {
            for (short s : soundPiece(i)) {
                sum += (double) s * s;
            }
        }
        return count == 0 ? 1 : (float) Math.min(1, LOUD / Math.sqrt(sum / count / PACKET + 1));
    }

    int soundPieces() {
        return sound.length / PIECE;
    }

    short[] soundPiece(int number) {
        return Adpcm.decode(Arrays.copyOfRange(sound, number * PIECE, (number + 1) * PIECE), 0);
    }

    // The way it is kept and sent: the text as it was written, then the sound

    byte[] pack() {
        return ByteBuffer.allocate(8 + text.length + sound.length).putInt(MAGIC).putInt(text.length).put(text).put(sound).array();
    }

    static PiEmote unpack(byte[] data) throws Problem {
        ByteBuffer in = ByteBuffer.wrap(data);
        if (data.length < 8 || data.length > MOST || in.getInt() != MAGIC) {
            throw new Problem("That is not an emote");
        }
        int size = in.getInt();
        if (size < 0 || size > in.remaining() || (in.remaining() - size) % PIECE != 0) {
            throw new Problem("That emote is damaged");
        }
        return new PiEmote(Arrays.copyOfRange(data, 8, 8 + size), Arrays.copyOfRange(data, 8 + size, data.length));
    }

    /** Made from the contents, so nobody can pass off one emote as another. Only letters, as older servers want it. */
    static String id(byte[] packed) {
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(packed);
            StringBuilder id = new StringBuilder("my_");
            for (int i = 0; i < 10; i++) {
                id.append((char) ('a' + (hash[i] >> 4 & 15))).append((char) ('a' + (hash[i] & 15)));
            }
            return id.toString();
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e); // every Java has it
        }
    }

    static boolean isId(String id) {
        return id.matches("my_[a-p]{20}");
    }
}
