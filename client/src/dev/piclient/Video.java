package dev.piclient;

import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.client.Minecraft;
import net.minecraft.sounds.SoundSource;
import org.lwjgl.system.MemoryUtil;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * A video, stream or radio from a web address, for the screens in the world. The launcher's media player unpacks it in a
 * program of its own, see media.py. It is your own one, or the one of another player nearby; then it keeps up with theirs.
 */
final class Video {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    static final int WIDTH = 640; // has to match media.py
    static final int HEIGHT = 360;
    static final int SLOT = Call.SLOTS; // the texture after the ones of a call
    private static final int PICTURE = 1;
    static final int SOUND = 2;
    private static final int NOTE = 3;
    static final int END = 4;
    private static final int TIME = 5;
    private static final int ADDRESS = 6;
    static final String SEARCH = "ytsearch1:"; // the best match on YouTube; media.py tells its address
    private static final int OFF = 900; // milliseconds apart from the others that nobody notices
    private static final long SETTLE = 6_000_000_000L; // nanoseconds until a jump shows its effect
    private static final int PIECE = 1920 * 4; // bytes of sound: 40 ms, two sides with 16 bits each
    private static final int LONGEST = WIDTH * HEIGHT * 4;

    /** One video, from pressing Play to its end. */
    private static final class Show {
        final AtomicReference<ByteBuffer> picture = new AtomicReference<>();
        final Voice voice = new Voice();
        final byte[] sound = new byte[PIECE];
        final Adpcm coder = new Adpcm();
        int filled;
        volatile String address;
        final String owner; // the player who shows it, or empty for your own
        final long number;
        volatile long at = -1; // milliseconds, as of `told`
        volatile long length;
        volatile long told;
        OutputStream orders;
        long nextShared;
        Process player;

        Show(String address, String owner, long number) {
            this.address = address;
            this.owner = owner;
            this.number = number;
        }

        long now() {
            return at + (System.nanoTime() - told) / 1_000_000;
        }
    }

    private static volatile Show live;
    private static boolean seen;
    static String status = "";
    private static long jumped;
    private static long lag = 400; // milliseconds that a jump takes, learned from the last ones

    private Video() {}

    static boolean possible() {
        return !command().isEmpty();
    }

    static boolean on() {
        return live != null;
    }

    /** Its first picture has arrived. */
    static boolean visible() {
        return live != null && seen;
    }

    private static List<String> command() {
        List<String> parts = new ArrayList<>();
        for (int i = 0; i < Integer.getInteger("piclient.player", 0); i++) {
            parts.add(System.getProperty("piclient.player." + i, ""));
        }
        return parts;
    }

    static String owner() {
        Show show = live;
        return show == null ? "" : show.owner;
    }

    static long number() {
        Show show = live;
        return show == null ? 0 : show.number;
    }

    static String address() {
        Show show = live;
        return show == null ? "" : show.address;
    }

    static boolean timeKnown() {
        Show show = live;
        return show != null && show.at >= 0;
    }

    /** Milliseconds from the beginning, or -1 for live. */
    static long time() {
        Show show = live;
        return show == null || show.length <= 0 ? -1 : show.now();
    }

    static void start(String address) {
        String whole = address.strip();
        whole = whole.contains("://") ? whole : "https://" + whole;
        start(new Show(whole, "", System.currentTimeMillis()), "-1");
    }

    /** See SEARCH. */
    static void find(String search) {
        start(new Show(search, "", System.currentTimeMillis()), "-1");
    }

    /** The video of another player, from where it is now. at: milliseconds, or -1 for live. */
    static void watch(String address, long at, String owner, long number) {
        start(new Show(address, owner, number), (at < 0 ? "-1" : String.valueOf(at / 1000.0)) + " shared");
    }

    /** at: how far the player who shows it is. */
    static void keepUp(long at) {
        Show show = live;
        long now = System.nanoTime();
        if (show == null || at < 0 || show.length <= 0 || show.at < 0 || now - show.told > 2_000_000_000L || now - jumped < SETTLE) {
            return;
        }
        long behind = at - show.now();
        if (TEST && now - tested > 5_000_000_000L) {
            tested = now;
            LOG.info("Video: {} ms behind", behind);
        }
        if (Math.abs(behind) < OFF || at > show.length - 2_000) {
            return;
        }
        if (jumped != 0 && now - jumped < 2 * SETTLE) { // the last jump missed by this much
            lag = Math.clamp(lag + behind, 0, 5_000);
        }
        jumped = now;
        order(show, "seek " + (at + lag) / 1000.0);
    }

    private static long tested;

    private static void order(Show show, String text) {
        try {
            synchronized (show) {
                if (show.orders != null) {
                    show.orders.write((text + "\n").getBytes(StandardCharsets.UTF_8));
                    show.orders.flush();
                }
            }
        } catch (IOException e) {
            LOG.debug("Video: {}", e.toString()); // it is over; the reader notices too
        }
    }

    private static void start(Show show, String second) {
        stop();
        if (show.address.isBlank() || !possible()) {
            return;
        }
        live = show;
        jumped = System.nanoTime();
        status = show.owner.isEmpty() ? "Loading…" : "Loading what " + Shared.name(show.owner) + " shows…";
        Tunnel.start("video", () -> watch(show, show.address.replace("\n", "") + "\n" + second + "\n"));
        Tunnel.start("video sound", () -> show.voice.play(() -> live == show));
    }

    static void stop() {
        Show old = live;
        live = null;
        seen = false;
        status = "";
        if (old != null) {
            synchronized (old) {
                if (old.player != null) {
                    old.player.destroy();
                }
            }
            MemoryUtil.memFree(old.picture.getAndSet(null));
        }
        if (Call.show == Call.Show.VIDEO) {
            Call.show(Call.Show.NOTHING);
        }
    }

    private static void watch(Show show, String request) {
        String end = "The video player stopped";
        try {
            Process player = new ProcessBuilder(command()).redirectError(ProcessBuilder.Redirect.DISCARD).start();
            synchronized (show) {
                show.player = player;
            }
            try (OutputStream to = player.getOutputStream(); DataInputStream from = new DataInputStream(player.getInputStream())) {
                to.write(request.getBytes(StandardCharsets.UTF_8));
                to.flush();
                synchronized (show) {
                    show.orders = to;
                }
                while (live == show) {
                    int kind = from.readUnsignedByte();
                    int size = from.readInt();
                    if (size < 0 || size > LONGEST) {
                        break;
                    }
                    byte[] data = from.readNBytes(size);
                    if (kind == PICTURE && size == LONGEST) {
                        picture(show, data);
                    } else if (kind == SOUND) {
                        sound(show, data);
                    } else if (kind == NOTE) {
                        String text = new String(data, StandardCharsets.UTF_8);
                        later(show, () -> tell(text));
                    } else if (kind == ADDRESS) {
                        show.address = new String(data, StandardCharsets.UTF_8); // what the others get to know
                    } else if (kind == TIME && size == 16) {
                        ByteBuffer times = ByteBuffer.wrap(data);
                        show.told = System.nanoTime();
                        show.at = times.getLong();
                        show.length = times.getLong();
                    } else if (kind == END) {
                        end = size == 0 ? "The video is over" : new String(data, StandardCharsets.UTF_8);
                        break;
                    }
                }
            } finally {
                player.destroy();
            }
        } catch (IOException e) {
            LOG.debug("Video: {}", e.toString());
        }
        String why = end;
        later(show, () -> {
            if (!show.owner.isEmpty()) {
                Shared.leave(show.owner, show.number); // not again and again
            }
            stop();
            tell(why);
            if (show.owner.isEmpty()) {
                Queue.next();
            }
        });
    }

    private static void tell(String text) {
        status = text;
        LOG.info("Video: {}", text);
        PiClient.flash(text, 6);
    }

    private static void later(Show show, Runnable work) {
        Minecraft.getInstance().execute(() -> {
            if (live == show) {
                work.run();
            }
        });
    }

    private static void picture(Show show, byte[] data) {
        ByteBuffer bytes = MemoryUtil.memAlloc(data.length).put(data).flip();
        MemoryUtil.memFree(show.picture.getAndSet(bytes)); // one that nobody looked at
        if (live != show) {
            MemoryUtil.memFree(show.picture.getAndSet(null));
        }
        long now = System.nanoTime();
        if (Call.show == Call.Show.VIDEO && show.owner.isEmpty() && now - show.nextShared >= 0) {
            long pause = Call.pause();
            show.nextShared = Math.max(show.nextShared + pause, now - pause);
            Call.filmed(Call.Show.VIDEO, half(data));
        }
    }

    private static int[] half(byte[] data) {
        int[] colors = new int[Jpeg.WIDTH * Jpeg.HEIGHT];
        int row = WIDTH * 4;
        for (int y = 0, i = 0; y < Jpeg.HEIGHT; y++) {
            for (int x = 0; x < Jpeg.WIDTH; x++, i++) {
                int at = y * 2 * row + x * 8;
                int color = 0;
                for (int c = 0; c < 3; c++) {
                    int sum = (data[at + c] & 255) + (data[at + c + 4] & 255) + (data[at + c + row] & 255) + (data[at + c + row + 4] & 255);
                    color = color << 8 | sum >> 2;
                }
                colors[i] = color;
            }
        }
        return colors;
    }

    private static void sound(Show show, byte[] data) {
        for (int at = 0; at < data.length; ) {
            int size = Math.min(PIECE - show.filled, data.length - at);
            System.arraycopy(data, at, show.sound, show.filled, size);
            show.filled += size;
            at += size;
            if (show.filled == PIECE) {
                show.filled = 0;
                short[] samples = new short[PIECE / 2];
                for (int i = 0; i < samples.length; i++) {
                    samples[i] = (short) (show.sound[i * 2] & 255 | show.sound[i * 2 + 1] << 8);
                }
                show.voice.hear(samples);
                if (Call.show == Call.Show.VIDEO && show.owner.isEmpty()) {
                    Call.shareSound(show.coder.encode(forCall(samples)));
                }
            }
        }
    }

    /** One side and half as many samples. */
    private static short[] forCall(short[] samples) {
        short[] out = new short[samples.length / 4];
        for (int i = 0; i < out.length; i++) {
            out[i] = (short) (samples[i * 4] + samples[i * 4 + 1] + samples[i * 4 + 2] + samples[i * 4 + 3] >> 2);
        }
        return out;
    }

    /** Before each frame: puts the newest picture on the screens. */
    static void frame() {
        Show show = live;
        ByteBuffer bytes = show == null ? null : show.picture.getAndSet(null);
        if (bytes == null) {
            return;
        }
        try {
            if (TEST && !seen) {
                LOG.info("First picture of the video: {}", Integer.toHexString(Integer.reverseBytes(bytes.getInt(LONGEST / 2 + WIDTH * 2)) >>> 8));
            }
            Compat.upload(SLOT, bytes, WIDTH, HEIGHT);
            seen = true;
            status = show.owner.isEmpty() ? "Playing" : "Playing what " + Shared.name(show.owner) + " shows";
        } finally {
            MemoryUtil.memFree(bytes);
        }
    }

    /** It gets quieter the farther you are from the screens. */
    static void tick(Minecraft mc) {
        Show show = live;
        if (show == null) {
            return;
        }
        if (mc.level == null) {
            Queue.clear();
            stop();
            return;
        }
        double far = show.owner.isEmpty() ? Props.distanceToScreen(mc) : Shared.distance(mc, show.owner);
        float near = (float) Math.clamp(6 / Math.max(far, 0.1), 0, 1) * (float) Math.clamp((48 - far) / 16, 0, 1);
        show.voice.volume = mc.options.getFinalSoundSourceVolume(SoundSource.RECORDS) * near;
    }
}
