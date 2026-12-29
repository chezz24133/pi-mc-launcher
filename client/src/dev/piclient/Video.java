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
 * program of its own, see media.py. Only you see and hear it, unless you choose to show it to the others in a call.
 */
final class Video {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    static final int WIDTH = 640; // has to match media.py
    static final int HEIGHT = 360;
    static final int SLOT = Call.SLOTS; // the texture after the ones of a call
    private static final int PICTURE = 1;
    private static final int SOUND = 2;
    private static final int NOTE = 3;
    private static final int PIECE = 1920 * 4; // bytes of sound: 40 ms, two sides with 16 bits each
    private static final int LONGEST = WIDTH * HEIGHT * 4;

    /** One video, from pressing Play to its end. */
    private static final class Show {
        final AtomicReference<ByteBuffer> picture = new AtomicReference<>();
        final Voice voice = new Voice();
        final byte[] sound = new byte[PIECE];
        final Adpcm coder = new Adpcm();
        int filled;
        long nextShared;
        Process player;
    }

    private static volatile Show live;
    private static boolean seen;
    static String status = "";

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

    static void start(String address) {
        stop();
        if (address.isBlank() || !possible()) {
            return;
        }
        Show show = new Show();
        live = show;
        status = "Loading…";
        Tunnel.start("video", () -> watch(show, address.strip()));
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

    private static void watch(Show show, String address) {
        String end = "The video player stopped";
        try {
            Process player = new ProcessBuilder(command()).redirectError(ProcessBuilder.Redirect.DISCARD).start();
            synchronized (show) {
                show.player = player;
            }
            try (OutputStream to = player.getOutputStream(); DataInputStream from = new DataInputStream(player.getInputStream())) {
                to.write((address.replace("\n", "") + "\n").getBytes(StandardCharsets.UTF_8));
                to.flush();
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
                    } else {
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
            stop();
            tell(why);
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
        if (Call.show == Call.Show.VIDEO && now - show.nextShared >= 0) {
            long pause = Call.pause();
            show.nextShared = Math.max(show.nextShared + pause, now - pause);
            Call.filmed(half(data));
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
                if (Call.show == Call.Show.VIDEO) {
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
            status = "Playing";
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
            stop();
            return;
        }
        double far = Props.distanceToScreen(mc);
        float near = (float) Math.clamp(6 / Math.max(far, 0.1), 0, 1) * (float) Math.clamp((48 - far) / 16, 0, 1);
        show.voice.volume = mc.options.getFinalSoundSourceVolume(SoundSource.RECORDS) * near;
    }
}
