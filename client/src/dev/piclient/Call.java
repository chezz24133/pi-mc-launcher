package dev.piclient;

import com.google.gson.Gson;
import com.google.gson.JsonObject;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.client.Minecraft;
import net.minecraft.client.resources.sounds.SimpleSoundInstance;
import net.minecraft.client.resources.sounds.SoundInstance;
import net.minecraft.resources.Identifier;
import net.minecraft.sounds.SoundSource;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * A call with friends: voices, and one picture from each player. State belongs to the game's main thread; the threads of
 * a call only share the fields marked volatile and the queues, and end as soon as {@link #live} is another call.
 */
public final class Call {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    private static final Gson GSON = new Gson();
    private static final Identifier BELL = Identifier.withDefaultNamespace("block.note_block.bell");
    private static final int SOUND = 1;
    private static final int PICTURE = 2;
    private static final int VIDEO_SOUND = 3;
    private static final int VIDEO_RATE = 24_000;
    private static final int ID = 16; // bytes in front of what others send
    private static final int LATE = 25; // packets of sound that wait before all of them are too old
    static final int SLOTS = 8; // textures for pictures, as many as players fit in a call

    /** What you let the others see. The names are the ones the friends server knows. */
    enum Show {
        NOTHING("", "Nothing"), WEBCAM("webcam", "Webcam"), GAME("game", "My game"), WORLD("world", "Camera"), VIDEO("video", "Video");

        final String id;
        final String title;

        Show(String id, String title) {
            this.id = id;
            this.title = title;
        }

        static String title(String id) {
            for (Show s : values()) {
                if (s.id.equals(id)) {
                    return s.title;
                }
            }
            return "";
        }
    }

    static final class Member {
        String id = "";
        String name = "";
        String shows = "";
        boolean mic;
        String face = "";
        String key = ""; // of its device, and what this call needs to use it
        String nonce = "";
    }

    private static final class People {
        List<Member> members = List.of();
        List<Member> ringing = List.of();
        boolean party; // it is the voice chat of your party
    }

    /** what: where it comes from. You may have switched to something else since. */
    private record Shot(Show what, int[] colors) {}

    /** One call, from picking up to hanging up. */
    private static final class Line {
        final BlockingQueue<byte[]> sound = new LinkedBlockingQueue<>();
        final Map<String, Reel> reels = new HashMap<>(); // only for the main thread
        final AtomicReference<Shot> camera = new AtomicReference<>(); // to be packed
        final AtomicReference<byte[]> picture = new AtomicReference<>(); // to be sent
        final Voice voice = new Voice();
        Keys.CallKeys keys; // null if the server is too old for encryption
        boolean recording;
        int heard;
        int videoHeard;
        boolean filming;
        final Map<String, Integer> counts = new HashMap<>();
        final Map<String, Long> since = new HashMap<>();
    }

    /** Pictures of someone else. The network brings them in heaps; this shows them as evenly as they were taken. */
    private static final class Reel {
        final ArrayDeque<int[]> waiting = new ArrayDeque<>();
        double pause = 60e6; // nanoseconds between two of them, on average
        long came;
        long shown;
        boolean flowing;

        void add(int[] colors) {
            long now = System.nanoTime();
            if (now - came < 1_000_000_000L) {
                pause += (now - came - pause) * 0.08;
            }
            came = now;
            waiting.add(colors);
            if (waiting.size() > 5) {
                waiting.remove();
            }
        }

        /** The one to show now, or null. One waits in reserve, and nobody notices when the next is late. */
        int[] next(long now) {
            if (waiting.isEmpty()) {
                flowing &= now - shown < pause * 2;
                return null;
            }
            if (!flowing && waiting.size() < 2 && now - came < pause) {
                return null;
            }
            double speed = waiting.size() > 2 ? 0.75 : waiting.size() == 2 ? 0.97 : 1.03;
            if (flowing && now - shown < pause * speed) {
                return null;
            }
            shown = flowing && now - shown < pause * 2 ? shown + (long) (pause * speed) : now;
            flowing = true;
            return waiting.remove();
        }
    }

    private static final int MOST_PER_SECOND = 20;
    private static final int LEAST_PER_SECOND = 6;
    private static final int UPLOAD = 180_000; // bytes in a second that one player may use for pictures
    private static final int TOGETHER = 1_600_000; // and all copies of all pictures, a bit less than the server passes on
    private static final int GOOD_SIZE = 7_000;

    private static People people = new People();
    static final Map<String, String> CALLERS = new LinkedHashMap<>(); // who is calling you, and their names
    private static volatile Line live;
    static volatile Show show = Show.NOTHING;
    static volatile boolean mic = true;
    private static final Map<String, Integer> SLOT = new HashMap<>();
    private static final Map<String, Long> SPOKE = new HashMap<>();
    private static final Map<String, Double> LOUD = new HashMap<>();
    private static final Map<String, Long> SEEN = new HashMap<>();
    private static int bell;

    private Call() {}

    static boolean active() {
        return live != null;
    }

    static List<Member> members() {
        return people.members;
    }

    /** You are in the voice chat of your party, and not in another call. */
    static boolean party() {
        return active() && people.party;
    }

    static Member member(UUID id) {
        String text = Friends.text(id);
        for (Member m : people.members) {
            if (m.id.equals(text)) {
                return m;
            }
        }
        return null;
    }

    static List<Member> ringing() {
        return people.ringing;
    }

    static void ring(Minecraft mc, String from, String name) {
        if (!Feature.CALLS.on()) {
            Friends.send("reject", "id", from);
            return;
        }
        CALLERS.put(from, name);
        bell = 0;
        PiClient.flash(name + " is calling you. Press " + MenuScreen.keyName(Settings.callKey), 5);
    }

    static void ringless(String from) {
        CALLERS.remove(from);
    }

    static void answer(String from) {
        CALLERS.remove(from);
        Friends.send("answer", "id", from);
    }

    static void reject(String from) {
        CALLERS.remove(from);
        Friends.send("reject", "id", from);
    }

    static void hangUp() {
        Friends.send("hangup");
        over();
    }

    /** Also when the connection is lost: the server ended the call then. */
    static void over() {
        live = null;
        show = Show.NOTHING;
        people = new People();
        SLOT.clear();
        SPOKE.clear();
        LOUD.clear();
        SEEN.clear();
        CALLERS.clear();
    }

    static void update(JsonObject message) {
        boolean alone = message.getAsJsonArray("members").isEmpty();
        if (alone) {
            Map<String, String> callers = new LinkedHashMap<>(CALLERS);
            over();
            CALLERS.putAll(callers); // someone else may be calling right now
            if (TEST) {
                LOG.info("Call: over");
            }
            return;
        }
        People before = people;
        people = GSON.fromJson(message, People.class);
        SLOT.keySet().removeIf(id -> people.members.stream().noneMatch(m -> m.id.equals(id)));
        for (Member m : people.members) { // the last picture of something else would be wrong now
            if (!m.id.equals(Friends.me) && before.members.stream().noneMatch(b -> b.id.equals(m.id) && b.shows.equals(m.shows))) {
                SEEN.remove(m.id);
                if (live != null) {
                    live.reels.remove(m.id);
                }
            }
        }
        if (TEST) {
            LOG.info("Call: {}", people.members.stream().map(m -> m.name + "/" + m.shows + "/" + m.mic).toList());
            LOG.info("Call is: {}", safety());
        }
    }

    static void show(Show what) {
        if (!active()) {
            return;
        }
        show = what;
        live.camera.set(null); // or a last picture of something else would go out
        live.picture.set(null);
        SEEN.remove(Friends.me);
        tell();
        startCamera();
    }

    static void mic(boolean on) {
        mic = on;
        tell();
        record();
    }

    private static void tell() {
        Friends.send("show", "what", show.id, "mic", mic);
    }

    // The threads of a call

    /** You picked up, or your call began. */
    static void begin(String ticket) {
        Line line = new Line();
        line.keys = Keys.call;
        show = Show.NOTHING;
        mic = true;
        live = line;
        Tunnel.start("call", () -> talk(line, ticket));
        Tunnel.start("voices", () -> {
            if (!line.voice.play(() -> live == line)) {
                problem(line, "No speakers found, you can't hear the others");
            }
        });
        record();
    }

    private static int bytesPerSecond() {
        List<Member> all = people.members;
        long showing = all.stream().filter(m -> !m.shows.isEmpty()).count();
        return (int) Math.min(UPLOAD, TOGETHER / Math.max(1, showing * (all.size() - 1)));
    }

    private static int perSecond() {
        return Math.clamp(bytesPerSecond() / GOOD_SIZE, LEAST_PER_SECOND, MOST_PER_SECOND);
    }

    /** Nanoseconds between two pictures of yours. Fewer when many players show something at once. */
    static long pause() {
        return 1_000_000_000L / perSecond();
    }

    /** What the others hear of the video you show them. */
    static void shareSound(byte[] packet) {
        Line line = live;
        if (line != null) {
            line.sound.add(packet(VIDEO_SOUND, packet));
        }
    }

    private static void talk(Line line, String ticket) throws IOException, InterruptedException {
        try (Wire wire = Wire.open(Friends.SERVER + "/media", true)) {
            wire.send(ticket);
            Tunnel.start("call sender", () -> {
                while (live == line) {
                    byte[] next = line.sound.size() > LATE ? null : line.sound.poll(20, TimeUnit.MILLISECONDS);
                    if (line.sound.size() > LATE) {
                        line.sound.clear();
                    }
                    send(wire, line, next);
                    send(wire, line, line.picture.getAndSet(null));
                }
                wire.close();
            });
            while (live == line) {
                if (wire.receive() instanceof ByteBuffer packet && packet.remaining() > ID + 1) {
                    byte[] data = packet.array();
                    String from = HexFormat.of().formatHex(data, 0, ID);
                    if (line.keys != null) {
                        byte[] inside = line.keys.unlock(from, Arrays.copyOfRange(data, ID, data.length));
                        if (inside == null) {
                            continue;
                        }
                        data = new byte[ID + inside.length];
                        System.arraycopy(inside, 0, data, ID, inside.length);
                    }
                    if (data[ID] == SOUND) {
                        byte[] sound = Arrays.copyOfRange(data, ID + 1, data.length);
                        line.voice.hear(from, sound, Voice.RATE);
                        later(line, () -> {
                            spoke(from, sound);
                            if (TEST && ++line.heard % 100 == 0) {
                                LOG.info("Sound of {}: {}", from, Math.round(Voice.loudness(Adpcm.decode(sound, 0))));
                            }
                        });
                    } else if (data[ID] == VIDEO_SOUND) {
                        if (Video.owner().equals(from)) {
                            continue; // you already hear it from the screen next to you
                        }
                        line.voice.hear(from + " video", Arrays.copyOfRange(data, ID + 1, data.length), VIDEO_RATE);
                        if (TEST) {
                            later(line, () -> {
                                if (++line.videoHeard % 100 == 0) {
                                    LOG.info("Video sound of {}", from);
                                }
                            });
                        }
                    } else if (data[ID] == PICTURE) {
                        try {
                            int[] colors = Jpeg.read(data, ID + 1);
                            later(line, () -> {
                            // one can still be on its way when its player stops showing anything
                            if (people.members.stream().anyMatch(m -> m.id.equals(from) && !m.shows.isEmpty())) {
                                line.reels.computeIfAbsent(from, id -> new Reel()).add(colors);
                            }
                        });
                        } catch (IOException | RuntimeException e) {
                            LOG.debug("Call: a picture could not be read: {}", e.toString());
                        }
                    }
                }
            }
        } catch (IOException e) {
            problem(line, "The call was cut off");
            later(line, Call::hangUp);
        }
    }

    private static void send(Wire wire, Line line, byte[] packet) throws IOException, InterruptedException {
        byte[] locked = packet == null || line.keys == null ? packet : line.keys.lock(packet);
        if (locked != null) {
            wire.send(locked, locked.length);
        }
    }

    /** Whether others could listen, for the player. */
    static String safety() {
        Line line = live;
        return line == null ? "" : line.keys == null ? "Not encrypted" : line.keys.about();
    }

    static byte[] packet(int kind, byte[] data) {
        byte[] packet = new byte[data.length + 1];
        packet[0] = (byte) kind;
        System.arraycopy(data, 0, packet, 1, data.length);
        return packet;
    }

    private static void later(Line line, Runnable work) {
        Minecraft.getInstance().execute(() -> {
            if (live == line) {
                work.run();
            }
        });
    }

    private static void problem(Line line, String text) {
        LOG.info("Call: {}", text);
        later(line, () -> PiClient.flash(text, 5));
    }

    private static void record() {
        Line line = live;
        if (line == null || !mic || line.recording) {
            return;
        }
        line.recording = true;
        Tunnel.start("microphone", () -> {
            boolean found = true;
            try {
                found = Voice.record(() -> live == line && mic, packet -> {
                    line.sound.add(packet(SOUND, packet));
                    later(line, () -> spoke(Friends.me, packet));
                });
            } finally {
                boolean missing = !found;
                later(line, () -> {
                    line.recording = false;
                    if (missing) {
                        PiClient.flash("No microphone found", 5);
                        mic(false);
                    } else {
                        record(); // it was switched on again in between
                    }
                });
            }
        });
    }

    /** Packs pictures, and runs the webcam while that is what you show. */
    private static void startCamera() {
        Line line = live;
        if (line == null || show == Show.NOTHING || line.filming) {
            return;
        }
        line.filming = true;
        Tunnel.start("pictures", () -> {
            Jpeg jpeg = new Jpeg();
            try {
                while (live == line && show != Show.NOTHING) {
                    if (show == Show.WEBCAM) {
                        Webcam.run(() -> live == line && show == Show.WEBCAM, Call::pause, colors -> pack(line, jpeg, new Shot(Show.WEBCAM, colors)));
                    }
                    Shot shot = line.camera.getAndSet(null);
                    if (shot == null) {
                        Thread.sleep(5);
                    } else {
                        pack(line, jpeg, shot);
                    }
                }
            } catch (IOException e) {
                problem(line, e.getMessage());
                later(line, () -> show(Show.NOTHING));
            } finally {
                later(line, () -> {
                    line.filming = false;
                    startCamera();
                });
            }
        });
    }

    private static void pack(Line line, Jpeg jpeg, Shot shot) throws IOException {
        byte[] picture = packet(PICTURE, jpeg.write(shot.colors, bytesPerSecond() / perSecond()));
        later(line, () -> {
            if (show == shot.what) {
                line.picture.set(picture);
                picture(Friends.me, shot.colors);
            }
        });
    }

    /** Before each frame of the game. */
    static void frame() {
        Line line = live;
        if (line != null) {
            long now = System.nanoTime();
            line.reels.forEach((from, reel) -> {
                int[] colors = reel.next(now);
                if (colors != null) {
                    picture(from, colors);
                    count(line, from);
                }
            });
        }
    }

    /** For the tests: how many pictures of someone really reach the screen. */
    private static void count(Line line, String from) {
        if (TEST && line.counts.merge(from, 1, Integer::sum) % 100 == 0) {
            long now = System.nanoTime();
            Long before = line.since.put(from, now);
            if (before != null) {
                LOG.info("Pictures of {}: {} a second", from, Math.round(100e9 / (now - before)));
            }
        }
    }

    /** A picture that the game drew. */
    static void filmed(Show what, int[] colors) {
        Line line = live;
        if (line != null) {
            line.camera.set(new Shot(what, colors));
        }
    }

    // What you see of the others

    private static void picture(String from, int[] colors) {
        if (people.members.stream().noneMatch(m -> m.id.equals(from))) {
            return;
        }
        Integer slot = SLOT.get(from);
        for (int i = 0; slot == null && i < SLOTS; i++) {
            if (!SLOT.containsValue(i)) {
                SLOT.put(from, slot = i);
            }
        }
        if (slot != null) {
            if (TEST && !SEEN.containsKey(from)) {
                LOG.info("First picture of {}: {}", from, Integer.toHexString(colors[Jpeg.WIDTH * 90 + 160] & 0xFFFFFF));
            }
            Compat.upload(slot, colors, Jpeg.WIDTH, Jpeg.HEIGHT);
            SEEN.put(from, System.nanoTime());
        }
    }

    /** The texture with this player's picture, or -1. */
    static int slot(String id) {
        return SEEN.containsKey(id) ? SLOT.getOrDefault(id, -1) : -1;
    }

    private static void spoke(String id, byte[] sound) {
        SPOKE.put(id, System.nanoTime());
        // Loudness is heard in steps: from about 250 for a whisper to 6000 for someone who shouts
        double loud = Math.log(Math.max(1, Voice.loudness(Adpcm.decode(sound, 0))) / 250) / Math.log(6000 / 250.0);
        LOUD.put(id, Math.clamp(loud, 0, 1));
    }

    /** How loud this player talks right now, from 0 to 1. */
    static double loud(UUID player) {
        String id = Friends.text(player);
        Long last = SPOKE.get(id);
        return last != null && System.nanoTime() - last < 150_000_000L ? LOUD.getOrDefault(id, 0.0) : 0;
    }

    static boolean speaks(String id) {
        Long last = SPOKE.get(id);
        return last != null && System.nanoTime() - last < 300_000_000L;
    }

    /**
     * What your screen with this number shows: your video, then the others in turn, or your own picture if there is neither.
     * That is "video", the id of a player, or empty.
     */
    static String contentForScreen(int number) {
        List<String> others = new ArrayList<>(people.members.stream().map(m -> m.id).filter(id -> !id.equals(Friends.me) && slot(id) >= 0).toList());
        if (Video.visible() && Video.owner().isEmpty()) {
            others.addFirst("video");
        }
        return !others.isEmpty() ? others.get(number % others.size()) : slot(Friends.me) >= 0 ? Friends.me : "";
    }

    /** The texture for a screen of yours (owner is empty) or of another player. Pictures of a call are only for those in it. */
    static int slotFor(String content, String owner) {
        if (content.equals("video")) {
            return Video.visible() && Video.owner().equals(owner) ? Video.SLOT : -1;
        }
        return content.isEmpty() ? -1 : slot(content);
    }

    static void tick(Minecraft mc) {
        Line line = live;
        if (line != null) {
            line.voice.volume = mc.options.getFinalSoundSourceVolume(SoundSource.VOICE);
        }
        if (!CALLERS.isEmpty() && bell++ % 40 == 0) {
            mc.getSoundManager().play(new SimpleSoundInstance(BELL, SoundSource.VOICE, 0.7f, bell % 80 < 40 ? 1.2f : 0.9f,
                    SoundInstance.createUnseededRandom(), false, 0, SoundInstance.Attenuation.NONE, 0, 0, 0, true));
        }
    }

    /** Small pictures at the side, and always what others can see and hear of you. */
    static void draw(Canvas g, Minecraft mc) {
        if (!active()) {
            return;
        }
        int w = 96;
        int h = 54;
        int x = g.width() - w - 6;
        int y = 44;
        for (Member m : people.members) {
            boolean me = m.id.equals(Friends.me);
            int slot = slot(m.id);
            String shows = me ? show.id : m.shows;
            String title = (me ? "You" : m.name) + (me ? mic ? "" : " (muted)" : m.mic ? "" : " (muted)");
            boolean picture = slot >= 0 && !shows.isEmpty() && (Feature.CALL_PICTURES.on() || me) && y + h + 14 < g.height();
            g.fill(x - 1, y - 1, x + w + 1, y + (picture ? h : 0) + 12, speaks(m.id) ? 0xFF3FBF5F : 0xA0000000);
            if (picture) {
                g.picture(slot, x, y, w, h);
                y += h;
            }
            g.fill(x, y, x + w, y + 11, 0xFF202020);
            g.text(mc.font, mc.font.plainSubstrByWidth(title, me && show != Show.NOTHING ? w - 8 - mc.font.width("LIVE") : w - 4), x + 2, y + 2, 0xFFFFFFFF, false);
            if (me && show != Show.NOTHING) {
                g.text(mc.font, "LIVE", x + w - 2 - mc.font.width("LIVE"), y + 2, 0xFFFF5555, false);
            }
            y += 15;
        }
    }
}
