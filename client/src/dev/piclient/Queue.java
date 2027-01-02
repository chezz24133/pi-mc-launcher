package dev.piclient;

import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.Minecraft;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** Songs that play on your screens one after the other. Your party can add some. The launcher looks each one up on YouTube. */
final class Queue {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final int MOST = 20;
    private static final int LONGEST = 100; // letters, as on the server

    /** by: who added it, or empty for you. */
    record Song(String title, String artist, String by) {
        String name() {
            return artist.isEmpty() ? title : title + ", " + artist;
        }

        private String search() {
            return Video.SEARCH + (artist + " " + title).strip();
        }
    }

    private static final List<Song> WAITING = new ArrayList<>();
    static boolean possible; // the server passes songs on

    private Queue() {}

    static List<Song> waiting() {
        return WAITING;
    }

    static void clear() {
        WAITING.clear();
    }

    /** One of your party whose video plays close to you, and who would get your song. */
    static String host(Minecraft mc) {
        if (!possible || Video.on() && Video.owner().isEmpty()) {
            return "";
        }
        for (Shared.Player p : Shared.players()) {
            if (p.video != null && Friends.state.party.stream().anyMatch(m -> m.id.equals(p.from)) && Shared.distance(mc, p.from) < 48) {
                return p.from;
            }
        }
        return "";
    }

    /** You pressed the button: onto the screen of someone in your party, or onto your own. */
    static void play(Minecraft mc, String title, String artist) {
        if (mc.player == null || title.isBlank()) {
            return;
        }
        String host = host(mc);
        if (!host.isEmpty()) {
            Friends.send("queue", "to", host, "title", cut(title), "artist", cut(artist));
            PiClient.flash("Asked " + Shared.name(host) + "'s screen to play " + title, 4);
            return;
        }
        if (Props.screens() == 0) {
            Props.putScreen(mc);
        }
        add(new Song(cut(title), cut(artist), ""));
    }

    /** Someone in your party did that, and your screen is the one. */
    static void asked(String from, String name, String title, String artist) {
        boolean known = Friends.state.party.stream().anyMatch(p -> p.id.equals(from));
        if (!Feature.PARTY_SONGS.on() || !known || title.isBlank() || !Video.on() || !Video.owner().isEmpty()) {
            return;
        }
        add(new Song(title, artist, name));
    }

    private static void add(Song song) {
        if (WAITING.size() >= MOST) {
            PiClient.flash("The queue is full", 4);
            return;
        }
        WAITING.add(song);
        LOG.info("Queue: {} waiting", WAITING.size());
        if (Video.on() && Video.owner().isEmpty()) {
            PiClient.flash((song.by.isEmpty() ? "Plays later: " : song.by + " added ") + song.name(), 4);
        } else {
            next();
        }
    }

    /** The one before is over, or you don't want to hear it any more. */
    static void next() {
        if (!WAITING.isEmpty()) {
            Song song = WAITING.removeFirst();
            LOG.info("Queue: next, {} waiting", WAITING.size());
            Video.find(song.search());
        }
    }

    private static String cut(String text) {
        return text.length() > LONGEST ? text.substring(0, text.offsetByCodePoints(0, text.codePointCount(0, LONGEST))) : text;
    }
}
