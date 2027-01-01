package dev.piclient;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** The sounds of added emotes. The game says what plays and how loud, a thread of its own keeps it going between two ticks. */
final class Jingles {
    private static final int PIECE_MS = PiEmote.PACKET * 1000 / PiEmote.RATE;
    private static final int AHEAD = 120; // milliseconds that wait at the speakers
    private static final int OFF = 400; // milliseconds out of step until it jumps
    private static final long QUIET = 1_500_000_000L; // nanoseconds without a word from the game
    private static final long REST = 5_000_000_000L; // nanoseconds until the speakers are let go

    /** who: the same one goes on with the same sound. age: milliseconds since the emote began. */
    record Now(String who, PiEmote emote, double age, float volume) {}

    private record Told(List<Now> all, long at) {}

    private static final class Track {
        PiEmote emote;
        long begin; // when its sound was at 0
        long next; // piece
    }

    private static volatile Told told = new Told(List.of(), 0);
    private static boolean running;

    private Jingles() {}

    /** In every tick, also with an empty list. */
    static void now(List<Now> all) {
        told = new Told(all, System.nanoTime());
        synchronized (Jingles.class) {
            if (running || all.isEmpty()) {
                return;
            }
            running = true;
        }
        Voice voice = new Voice();
        boolean[] on = {true};
        Tunnel.start("emote speakers", () -> voice.play(() -> {
            synchronized (on) {
                return on[0];
            }
        }));
        Tunnel.start("emote sounds", () -> {
            try {
                feed(voice);
            } finally {
                synchronized (on) {
                    on[0] = false;
                }
                synchronized (Jingles.class) {
                    running = false;
                }
            }
        });
    }

    private static void feed(Voice voice) throws InterruptedException {
        Map<String, Track> tracks = new HashMap<>();
        long used = System.nanoTime();
        while (System.nanoTime() - used < REST) {
            Told told = Jingles.told;
            long time = System.nanoTime();
            List<Now> all = time - told.at > QUIET ? new ArrayList<>() : told.all;
            Set<String> names = new HashSet<>();
            for (Now now : all) {
                names.add(now.who);
                used = time;
                play(voice, tracks.computeIfAbsent(now.who, who -> new Track()), now, told.at - (long) (now.age * 1e6), time);
            }
            tracks.keySet().retainAll(names);
            Thread.sleep(8);
        }
    }

    private static void play(Voice voice, Track track, Now now, long begin, long time) {
        if (track.emote != now.emote || Math.abs(track.begin - begin) > OFF * 1_000_000L) {
            track.emote = now.emote;
            track.begin = begin;
            track.next = Math.max(0, (time - begin) / 1_000_000 / PIECE_MS);
        }
        int count = now.emote.soundPieces();
        long until = ((time - track.begin) / 1_000_000 + AHEAD) / PIECE_MS;
        for (; track.next < until; track.next++) {
            if (track.next >= count && !now.emote.loop) {
                return;
            }
            int number = (int) (track.next % count);
            if (number >= now.emote.sound.ready()) {
                continue; // still on its way. It stays in time with the moves meanwhile
            }
            short[] samples = now.emote.sound.piece(number);
            float volume = now.volume * now.emote.gain();
            for (int i = 0; i < samples.length; i++) {
                samples[i] = (short) (samples[i] * volume);
            }
            voice.hear(now.who, samples, PiEmote.RATE);
        }
    }
}
