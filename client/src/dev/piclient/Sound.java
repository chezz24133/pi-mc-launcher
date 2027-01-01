package dev.piclient;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.ByteBuffer;
import java.nio.channels.FileChannel;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.Arrays;

/**
 * The sound of an added emote, in pieces of {@link PiEmote#PIECE} bytes. A short one is kept in memory and a long one in a
 * file, so it can be as long as it likes. One that is still on its way can be played already. One thread adds, any can read.
 */
final class Sound {
    static final Sound NONE = new Sound(new byte[0]);
    private static final int IN_MEMORY = 1 << 20;
    private static final int TRIED = 1500; // pieces that tell how loud it is, half a minute of them

    private final byte[] memory; // or null, and then it is in the file
    private final FileChannel file;
    private final long from; // where it starts in there
    private volatile long size; // bytes that are here
    private volatile long all; // bytes that it will have
    private volatile boolean broken;
    private volatile double power; // on average, of what is here
    private double sum;
    private int measured;

    private Sound(byte[] memory, FileChannel file, long from, long size, long all) {
        this.memory = memory;
        this.file = file;
        this.from = from;
        this.size = size;
        this.all = all;
    }

    Sound(byte[] whole) {
        this(whole, null, 0, whole.length, whole.length);
        tryOut();
    }

    /** The rest of this file, which has to stay as it is. */
    static Sound in(Path path, long from) throws IOException {
        FileChannel file = FileChannel.open(path, StandardOpenOption.READ);
        long size = file.size() - from;
        if (size > IN_MEMORY) {
            Sound sound = new Sound(null, file, from, size, size); // the file is let go together with this
            sound.tryOut();
            return sound;
        }
        try (file) {
            ByteBuffer bytes = ByteBuffer.allocate((int) size);
            while (bytes.hasRemaining() && file.read(bytes, from + bytes.position()) >= 0) {
                // goes on until all of it is here
            }
            return new Sound(bytes.array());
        }
    }

    /** One that comes bit by bit. all: how many bytes, or -1 if nobody knows yet. folder: for a file that deletes itself. */
    static Sound coming(Path folder, long all) throws IOException {
        if (all >= 0 && all <= IN_MEMORY) {
            return new Sound(new byte[(int) all], null, 0, 0, all);
        }
        Files.createDirectories(folder);
        Path path = Files.createTempFile(folder, "sound", ".tmp");
        return new Sound(null, FileChannel.open(path, StandardOpenOption.READ, StandardOpenOption.WRITE, StandardOpenOption.DELETE_ON_CLOSE), 0, 0, all);
    }

    void add(byte[] data, int start, int count) throws IOException {
        if (memory != null) {
            System.arraycopy(data, start, memory, (int) size, count);
        } else {
            ByteBuffer bytes = ByteBuffer.wrap(data, start, count);
            for (long at = size; bytes.hasRemaining();) {
                at += file.write(bytes, at);
            }
        }
        size += count;
        for (; measured < ready(); measured++) {
            sum += power(measured);
        }
        power = measured == 0 ? 0 : sum / measured;
    }

    /** Nothing more comes. */
    void finish() {
        if (all < 0) {
            all = size;
        }
        broken = size != all;
    }

    /** It ended too early, or was a wrong one. */
    void breakOff() {
        broken = true;
    }

    boolean broken() {
        return broken;
    }

    private void tryOut() {
        int count = pieces();
        int tries = Math.min(count, TRIED);
        for (int i = 0; i < tries; i++) {
            sum += power((int) ((long) i * count / tries));
        }
        power = tries == 0 ? 0 : sum / tries;
    }

    private double power(int number) {
        double loud = 0;
        for (short s : piece(number)) {
            loud += (double) s * s;
        }
        return loud / PiEmote.PACKET;
    }

    /** The square of how loud it is. */
    double power() {
        return power;
    }

    long bytes() {
        return Math.max(all, 0);
    }

    /** Also those that are still on their way. */
    int pieces() {
        return (int) Math.min(Integer.MAX_VALUE, bytes() / PiEmote.PIECE);
    }

    int ready() {
        return (int) Math.min(Integer.MAX_VALUE, size / PiEmote.PIECE);
    }

    short[] piece(int number) {
        return Adpcm.decode(read((long) number * PiEmote.PIECE, PiEmote.PIECE), 0);
    }

    /** A part that is here. */
    byte[] read(long at, int count) {
        if (memory != null) {
            return Arrays.copyOfRange(memory, (int) at, (int) at + count);
        }
        ByteBuffer bytes = ByteBuffer.allocate(count);
        try {
            while (bytes.hasRemaining() && file.read(bytes, from + at + bytes.position()) >= 0) {
                // goes on until all of it is here
            }
        } catch (IOException e) {
            throw new UncheckedIOException(e);
        }
        return bytes.array();
    }

    /** Turns samples into pieces, however many come at once. */
    static final class Maker {
        private final Sound to;
        private final Adpcm coder = new Adpcm();
        private final short[] waiting = new short[PiEmote.PACKET];
        private int count;

        Maker(Sound to) {
            this.to = to;
        }

        void add(short[] samples) throws IOException {
            for (int at = 0; at < samples.length;) {
                int some = Math.min(samples.length - at, waiting.length - count);
                System.arraycopy(samples, at, waiting, count, some);
                at += some;
                count += some;
                if (count == waiting.length) {
                    write();
                }
            }
        }

        private void write() throws IOException {
            Arrays.fill(waiting, count, waiting.length, (short) 0);
            byte[] piece = coder.encode(waiting);
            to.add(piece, 0, piece.length);
            count = 0;
        }

        void finish() throws IOException {
            if (count > 0) {
                write();
            }
            to.finish();
        }
    }
}
