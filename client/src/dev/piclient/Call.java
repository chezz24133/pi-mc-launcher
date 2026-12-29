package dev.piclient;

import com.google.gson.Gson;
import com.google.gson.JsonObject;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.Arrays;
import java.util.HashMap;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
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
    private static final int ID = 16; // bytes in front of what others send
    private static final int LATE = 25; // packets of sound that wait before all of them are too old
    static final int SLOTS = 8; // textures for pictures, as many as players fit in a call

    /** What you let the others see. The names are the ones the friends server knows. */
    enum Show {
        NOTHING("", "Nothing", 0), WEBCAM("webcam", "Webcam", 10), GAME("game", "My game", 8), WORLD("world", "World camera", 5);

        final String id;
        final String title;
        final long pause;

        Show(String id, String title, int perSecond) {
            this.id = id;
            this.title = title;
            this.pause = perSecond == 0 ? 0 : 1_000_000_000L / perSecond;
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
    }

    private static final class People {
        List<Member> members = List.of();
        List<Member> ringing = List.of();
    }

    /** One call, from picking up to hanging up. */
    private static final class Line {
        final BlockingQueue<byte[]> sound = new LinkedBlockingQueue<>();
        final AtomicReference<int[]> camera = new AtomicReference<>(); // to be packed
        final AtomicReference<byte[]> picture = new AtomicReference<>(); // to be sent
        final Voice voice = new Voice();
        boolean recording;
        int heard;
        boolean filming;
    }

    private static People people = new People();
    static final Map<String, String> CALLERS = new LinkedHashMap<>(); // who is calling you, and their names
    private static volatile Line live;
    static volatile Show show = Show.NOTHING;
    static volatile boolean mic = true;
    private static final Map<String, Integer> SLOT = new HashMap<>();
    private static final Map<String, Long> SPOKE = new HashMap<>();
    private static final Map<String, Long> SEEN = new HashMap<>();
    private static int bell;

    private Call() {}

    static boolean active() {
        return live != null;
    }

    static List<Member> members() {
        return people.members;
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
            }
        }
        if (TEST) {
            LOG.info("Call: {}", people.members.stream().map(m -> m.name + "/" + m.shows + "/" + m.mic).toList());
        }
    }

    static void show(Show what) {
        if (!active()) {
            return;
        }
        show = what;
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

    private static void talk(Line line, String ticket) throws IOException, InterruptedException {
        try (Wire wire = Wire.open(Friends.SERVER + "/media", true)) {
            wire.send(ticket);
            Tunnel.start("call sender", () -> {
                while (live == line) {
                    byte[] next = line.sound.size() > LATE ? null : line.sound.poll(20, TimeUnit.MILLISECONDS);
                    if (line.sound.size() > LATE) {
                        line.sound.clear();
                    }
                    if (next != null) {
                        send(wire, SOUND, next);
                    }
                    byte[] picture = line.picture.getAndSet(null);
                    if (picture != null) {
                        send(wire, PICTURE, picture);
                    }
                }
                wire.close();
            });
            while (live == line) {
                if (wire.receive() instanceof ByteBuffer packet && packet.remaining() > ID + 1) {
                    byte[] data = packet.array();
                    String from = HexFormat.of().formatHex(data, 0, ID);
                    if (data[ID] == SOUND) {
                        byte[] sound = Arrays.copyOfRange(data, ID + 1, data.length);
                        line.voice.hear(from, sound);
                        later(line, () -> {
                            SPOKE.put(from, System.nanoTime());
                            if (TEST && ++line.heard % 100 == 0) {
                                LOG.info("Sound of {}: {}", from, Math.round(Voice.loudness(Adpcm.decode(sound, 0))));
                            }
                        });
                    } else if (data[ID] == PICTURE) {
                        try {
                            int[] colors = Jpeg.read(data, ID + 1);
                            later(line, () -> picture(from, colors));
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

    private static void send(Wire wire, int kind, byte[] data) throws IOException, InterruptedException {
        byte[] packet = new byte[data.length + 1];
        packet[0] = (byte) kind;
        System.arraycopy(data, 0, packet, 1, data.length);
        wire.send(packet, packet.length);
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
                    line.sound.add(packet);
                    later(line, () -> SPOKE.put(Friends.me, System.nanoTime()));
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
                        Webcam.run(() -> live == line && show == Show.WEBCAM, Show.WEBCAM.pause, colors -> pack(line, jpeg, colors));
                    }
                    int[] colors = line.camera.getAndSet(null);
                    if (colors == null) {
                        Thread.sleep(5);
                    } else if (show != Show.WEBCAM) {
                        pack(line, jpeg, colors);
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

    private static void pack(Line line, Jpeg jpeg, int[] colors) throws IOException {
        line.picture.set(jpeg.write(colors));
        later(line, () -> {
            if (show != Show.NOTHING) {
                picture(Friends.me, colors);
            }
        });
    }

    /** A picture that the game drew. */
    static void filmed(int[] colors) {
        Line line = live;
        if (line != null) {
            line.camera.set(colors);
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

    static boolean speaks(String id) {
        Long last = SPOKE.get(id);
        return last != null && System.nanoTime() - last < 300_000_000L;
    }

    /** Whose picture the screen with this number shows: the others in turn, or your own while they show nothing. */
    static int slotForScreen(int number) {
        List<Integer> others = people.members.stream().filter(m -> !m.id.equals(Friends.me)).map(m -> slot(m.id)).filter(s -> s >= 0).toList();
        return others.isEmpty() ? slot(Friends.me) : others.get(number % others.size());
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
