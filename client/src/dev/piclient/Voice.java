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
import org.lwjgl.openal.EXTThreadLocalContext;

/** The microphone, and the voices of the others. It has its own way to the speakers, next to the one of the game. */
final class Voice {
    static final int RATE = 16_000;
    private static final int PACKET = 640; // samples, 40 ms
    private static final int LOUD = 260; // quieter than this is only noise
    private static final int HOLD = 12; // packets that still go out after the last loud one, so that words keep their end
    private static final int FIRST = 3; // packets to collect before a voice starts, against gaps
    private static final int MOST = 10; // later ones are dropped, or the voice would lag behind
    private static final int LONGEST = Adpcm.HEAD + PACKET;

    private record Heard(String from, short[] samples, int format, int rate) {}

    private static final class Speaker {
        final int source = AL10.alGenSources();
        final ArrayDeque<Integer> free = new ArrayDeque<>();
        int made;
    }

    private final BlockingQueue<Heard> inbox = new LinkedBlockingQueue<>(200);
    volatile float volume = 1;

    /** Records until told to stop. The microphone is only open while this runs. Returns false if there is none. */
    static boolean record(BooleanSupplier on, Consumer<byte[]> send) throws InterruptedException {
        long device = ALC11.alcCaptureOpenDevice((ByteBuffer) null, RATE, AL10.AL_FORMAT_MONO16, PACKET * 8);
        if (device == 0) {
            return false;
        }
        try {
            ALC11.alcCaptureStart(device);
            Adpcm coder = new Adpcm();
            short[] samples = new short[PACKET];
            int hold = 0;
            while (on.getAsBoolean()) {
                if (ALC10.alcGetInteger(device, ALC11.ALC_CAPTURE_SAMPLES) < PACKET) {
                    Thread.sleep(8);
                    continue;
                }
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

    /** Both sides of a video, at 48 kHz. */
    void hear(short[] samples) {
        inbox.offer(new Heard("", samples, AL10.AL_FORMAT_STEREO16, 48_000));
    }

    /** Plays the voices until told to stop. Returns false if there are no speakers. */
    boolean play(BooleanSupplier on) throws InterruptedException {
        long device = ALC10.alcOpenDevice((ByteBuffer) null);
        if (device == 0) {
            return false;
        }
        long context = ALC10.alcCreateContext(device, (IntBuffer) null);
        // Only for this thread: the game's own sound must not notice
        if (context == 0 || !EXTThreadLocalContext.alcSetThreadContext(context)) {
            ALC10.alcCloseDevice(device);
            return false;
        }
        try {
            AL.createCapabilities(ALC.createCapabilities(device));
            Map<String, Speaker> speakers = new HashMap<>();
            while (on.getAsBoolean()) {
                Heard heard = inbox.poll(100, TimeUnit.MILLISECONDS);
                if (heard != null) {
                    say(speakers.computeIfAbsent(heard.from, id -> new Speaker()), heard);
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
        for (int done = AL10.alGetSourcei(s.source, AL10.AL_BUFFERS_PROCESSED); done > 0; done--) {
            s.free.add(AL10.alSourceUnqueueBuffers(s.source));
        }
        if (s.free.isEmpty()) {
            if (s.made == MOST) {
                return;
            }
            s.made++;
            s.free.add(AL10.alGenBuffers());
        }
        int buffer = s.free.poll();
        AL10.alBufferData(buffer, heard.format, heard.samples, heard.rate);
        AL10.alSourceQueueBuffers(s.source, buffer);
        AL10.alSourcef(s.source, AL10.AL_GAIN, volume);
        if (AL10.alGetSourcei(s.source, AL10.AL_SOURCE_STATE) != AL10.AL_PLAYING
                && AL10.alGetSourcei(s.source, AL10.AL_BUFFERS_QUEUED) >= FIRST) {
            AL10.alSourcePlay(s.source);
        }
    }
}
