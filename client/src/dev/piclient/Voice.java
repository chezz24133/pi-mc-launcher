package dev.piclient;

import java.nio.ByteBuffer;
import java.nio.IntBuffer;
import java.util.ArrayDeque;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.function.BooleanSupplier;
import java.util.function.Consumer;
import org.lwjgl.openal.AL;
import org.lwjgl.openal.AL10;
import org.lwjgl.openal.ALC;
import org.lwjgl.openal.ALC10;
import org.lwjgl.openal.ALC11;
import org.lwjgl.openal.ALCCapabilities;
import org.lwjgl.openal.EXTDisconnect;
import org.lwjgl.openal.EXTThreadLocalContext;
import org.lwjgl.openal.EnumerateAllExt;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * The microphone, the voices of the others, and the sound of videos. It has its own way to the speakers, next to the one of the
 * game, and like the game it moves on when the speakers change: headphones that connect, or a screen that sleeps.
 */
final class Voice {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    static final int RATE = 16_000;
    private static final int PACKET = 640; // samples, 40 ms
    private static final int LOUD = 260; // quieter than this is only noise
    private static final int HOLD = 12; // packets that still go out after the last loud one, so that words keep their end
    private static final int FIRST = 3; // packets to collect before a voice starts, against gaps
    private static final int MOST = 10; // later ones are dropped, or the voice would lag behind
    private static final int VIDEO_FIRST = 15; // 0.6 seconds, as media.py sends sound that much ahead of the pictures
    private static final int VIDEO_AGAIN = 6; // after a gap
    private static final int VIDEO_MOST = 40;
    private static final long SILENT = 2_000_000_000L; // nanoseconds without any sound, not even a quiet one
    private static final long LOOK = 1_000_000_000L; // nanoseconds between two looks at the speakers
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    private static final int LONGEST = Adpcm.HEAD + PACKET;

    private record Heard(String from, short[] samples, int format, int rate) {}

    private static final class Speaker {
        final int source = AL10.alGenSources();
        final ArrayDeque<Integer> free = new ArrayDeque<>();
        int made;
        boolean played;
    }

    private final BlockingQueue<Heard> inbox = new LinkedBlockingQueue<>(200);
    volatile float volume = 1;
    static volatile String wanted = ""; // the speakers chosen in Minecraft's settings
    private int pieces;

    /** Records until told to stop. The microphone is only open while this runs. Returns false if there is none at the start. */
    static boolean record(BooleanSupplier on, Consumer<byte[]> send) throws InterruptedException {
        boolean ever = false;
        while (on.getAsBoolean()) {
            if (recordOnOne(on, send)) {
                ever = true;
            } else if (!ever) {
                return false;
            }
            for (int i = 0; i < 10 && on.getAsBoolean(); i++) {
                Thread.sleep(50); // it was unplugged, maybe another one takes its place
            }
        }
        return true;
    }

    /** Until told to stop, or until this microphone is gone. */
    private static boolean recordOnOne(BooleanSupplier on, Consumer<byte[]> send) throws InterruptedException {
        long device = ALC11.alcCaptureOpenDevice((ByteBuffer) null, RATE, AL10.AL_FORMAT_MONO16, PACKET * 8);
        if (device == 0) {
            return false;
        }
        try {
            ALC11.alcCaptureStart(device);
            Adpcm coder = new Adpcm();
            short[] samples = new short[PACKET];
            int hold = 0;
            long last = System.nanoTime();
            while (on.getAsBoolean()) {
                if (ALC10.alcGetInteger(device, ALC11.ALC_CAPTURE_SAMPLES) < PACKET) {
                    if (System.nanoTime() - last > SILENT) {
                        LOG.info("The microphone is gone, looking for another one");
                        break;
                    }
                    Thread.sleep(8);
                    continue;
                }
                last = System.nanoTime();
                ALC11.alcCaptureSamples(device, samples, PACKET);
                hold = loudness(samples) > LOUD ? HOLD : hold - 1;
                if (hold > 0) {
                    send.accept(coder.encode(samples));
                }
            }
            ALC11.alcCaptureStop(device);
        } finally {
            ALC11.alcCaptureCloseDevice(device);
        }
        return true;
    }

    static double loudness(short[] samples) {
        double sum = 0;
        for (short s : samples) {
            sum += (double) s * s;
        }
        return Math.sqrt(sum / samples.length);
    }

    void hear(String from, byte[] data, int rate) {
        if (data.length > Adpcm.HEAD && data.length <= LONGEST) {
            inbox.offer(new Heard(from, Adpcm.decode(data, 0), AL10.AL_FORMAT_MONO16, rate));
        }
    }

    /** The same, already decoded. */
    void hear(String from, short[] samples, int rate) {
        inbox.offer(new Heard(from, samples, AL10.AL_FORMAT_MONO16, rate));
    }

    /** Both sides of a video, at 48 kHz. */
    void hear(short[] samples) {
        inbox.offer(new Heard("", samples, AL10.AL_FORMAT_STEREO16, 48_000));
    }

    /** Plays what it hears until told to stop. Returns false if there are no speakers at the start. */
    boolean play(BooleanSupplier on) throws InterruptedException {
        boolean ever = false;
        while (on.getAsBoolean()) {
            if (playOnOne(on)) {
                ever = true;
            } else if (!ever) {
                return false;
            } else {
                Thread.sleep(500); // between two devices there may be none
            }
            inbox.clear(); // what waited is old by now
        }
        return true;
    }

    private static String usual() {
        ALC10.alcGetString(0, EnumerateAllExt.ALC_ALL_DEVICES_SPECIFIER); // or some versions of OpenAL answer from memory
        String name = ALC10.alcGetString(0, EnumerateAllExt.ALC_DEFAULT_ALL_DEVICES_SPECIFIER);
        return name == null ? "" : name;
    }

    /** Until told to stop, or until these speakers are gone or no longer the ones to use. Returns false if there are none. */
    private boolean playOnOne(BooleanSupplier on) throws InterruptedException {
        String chosen = wanted;
        String usual = usual();
        long device = chosen.isEmpty() ? 0 : ALC10.alcOpenDevice(chosen);
        if (device == 0) {
            device = ALC10.alcOpenDevice((ByteBuffer) null);
        }
        if (device == 0) {
            return false;
        }
        long context = ALC10.alcCreateContext(device, (IntBuffer) null);
        // Only for this thread: the game's own sound must not notice
        if (context == 0 || !EXTThreadLocalContext.alcSetThreadContext(context)) {
            if (context != 0) {
                ALC10.alcDestroyContext(context);
            }
            ALC10.alcCloseDevice(device);
            return false;
        }
        try {
            ALCCapabilities can = ALC.createCapabilities(device);
            AL.createCapabilities(can);
            Map<String, Speaker> speakers = new HashMap<>();
            long looked = System.nanoTime();
            while (on.getAsBoolean()) {
                Heard heard = inbox.poll(100, TimeUnit.MILLISECONDS);
                if (heard != null) {
                    say(speakers.computeIfAbsent(heard.from, id -> new Speaker()), heard);
                }
                if (System.nanoTime() - looked > LOOK) {
                    looked = System.nanoTime();
                    boolean gone = can.ALC_EXT_disconnect && ALC10.alcGetInteger(device, EXTDisconnect.ALC_CONNECTED) == 0;
                    if (gone || !chosen.equals(wanted) || chosen.isEmpty() && !usual.equals(usual())) {
                        LOG.info("The speakers changed, sound of calls and videos moves on");
                        break;
                    }
                }
            }
        } finally {
            AL.setCurrentThread(null);
            EXTThreadLocalContext.alcSetThreadContext(0);
            ALC10.alcDestroyContext(context); // together with its sources
            ALC10.alcCloseDevice(device);
        }
        return true;
    }

    private void say(Speaker s, Heard heard) {
        boolean video = heard.format == AL10.AL_FORMAT_STEREO16;
        for (int done = AL10.alGetSourcei(s.source, AL10.AL_BUFFERS_PROCESSED); done > 0; done--) {
            s.free.add(AL10.alSourceUnqueueBuffers(s.source));
        }
        if (s.free.isEmpty()) {
            if (s.made == (video ? VIDEO_MOST : MOST)) {
                return;
            }
            s.made++;
            s.free.add(AL10.alGenBuffers());
        }
        int buffer = s.free.poll();
        AL10.alBufferData(buffer, heard.format, heard.samples, heard.rate);
        AL10.alSourceQueueBuffers(s.source, buffer);
        AL10.alSourcef(s.source, AL10.AL_GAIN, volume);
        int waiting = AL10.alGetSourcei(s.source, AL10.AL_BUFFERS_QUEUED);
        if (video) { // no two clocks run alike. Nobody hears one percent, but everybody hears a gap
            AL10.alSourcef(s.source, AL10.AL_PITCH, waiting > VIDEO_FIRST + 6 ? 1.01f : waiting < VIDEO_FIRST - 6 ? 0.99f : 1);
        }
        if (AL10.alGetSourcei(s.source, AL10.AL_SOURCE_STATE) != AL10.AL_PLAYING
                && waiting >= (!video ? FIRST : s.played ? VIDEO_AGAIN : VIDEO_FIRST)) {
            if (TEST && video) {
                LOG.info(s.played ? "Video: a gap in the sound" : "Video: the sound begins");
            }
            s.played = true;
            AL10.alSourcePlay(s.source);
        }
        if (TEST && video && ++pieces % 125 == 0) {
            LOG.info("Video: 5 seconds of sound, {} pieces wait, volume {}", waiting, volume);
        }
    }
}
