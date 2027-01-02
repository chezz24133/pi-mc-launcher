package dev.piclient;

import com.google.gson.Gson;
import com.google.gson.JsonObject;
import com.google.gson.JsonPrimitive;
import com.google.gson.JsonSyntaxException;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicReference;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** What plays on your phone (KDE Connect) or computer. The launcher's music.py finds out, and passes on what you press. */
public final class Music {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final Gson GSON = new Gson();
    private static final int SLOT = 9;
    static final int COVER = 96; // pixels, as in music.py
    static final int HUD_W = 134;
    static final int HUD_H = 28;
    private static final long REST = 20_000_000_000L; // before it is started again
    private static final long LINGER = 30_000_000_000L; // it goes on after the last time someone looked
    private static final long PAUSED = 10_000_000_000L; // then the HUD hides it

    /** The names are the ones in music.py. */
    static final class Song {
        String id = "";
        String title = "";
        String artist = "";
        String album = "";
        String cover = "";
        String app = "";
        String phone = "";
        int battery = -1;
        boolean charging;
        boolean playing;
        long at;
        long length;
        float volume = -1;
        boolean next;
        boolean previous;
        boolean seek;
        Boolean shuffle;
        String repeat;
        transient long told;

        long time() {
            long now = at + (playing ? (System.nanoTime() - told) / 1_000_000 : 0);
            return length > 0 ? Math.clamp(now, 0, length) : Math.max(0, now);
        }
    }

    static final class Source {
        String id = "";
        String name = "";
    }

    private static final class Message {
        String t;
        Song now;
        List<Source> players;
        String of;
        String data;
    }

    private static final AtomicReference<int[]> PICTURE = new AtomicReference<>();
    private static volatile Song now;
    private static volatile List<Source> sources = List.of();
    private static volatile String pictureOf = "";
    private static String uploaded = "";
    private static volatile Process helper;
    private static long started;
    private static long wanted;
    private static long played;
    private static long refreshed;

    private Music() {}

    private static List<String> command() {
        List<String> parts = new ArrayList<>();
        int count = Integer.getInteger("piclient.music", 0);
        for (int i = 0; i < count; i++) {
            parts.add(System.getProperty("piclient.music." + i, ""));
        }
        return parts;
    }

    static boolean possible() {
        return Integer.getInteger("piclient.music", 0) > 0;
    }

    static Song now() {
        return now;
    }

    static List<Source> sources() {
        return sources;
    }

    static void tick(Minecraft mc) {
        long time = System.nanoTime();
        boolean open = Compat.screen(mc) instanceof MusicScreen;
        boolean share = Feature.SHARE_SONG.on() && Queue.possible && Friends.state.party.size() > 1;
        if (open || Feature.MUSIC.on() && mc.player != null || share) {
            wanted = time;
        }
        boolean want = wanted != 0 && time - wanted < LINGER && possible();
        Process running = helper;
        if (want && running == null && (started == 0 || time - started > REST)) {
            started = time;
            start();
        } else if (!want && running != null) {
            running.destroy();
        }
        Song song = now;
        if (song != null && song.playing) {
            played = time;
        }
        tell(share && onHud(false) ? song : null, time);
        if (open && time - refreshed > 5_000_000_000L) {
            refreshed = time;
            order("refresh", null);
        }
    }

    private static String toldTitle = "";
    private static long toldAt;

    /** What your party gets to know. null: nothing. */
    private static void tell(Song song, long time) {
        String title = song == null ? "" : song.title;
        String key = title.isBlank() ? "" : title + "\n" + song.artist;
        if (key.equals(toldTitle) || !Queue.possible || time - toldAt < 5_000_000_000L) {
            return;
        }
        toldTitle = key;
        toldAt = time;
        Friends.send("song", "title", title, "artist", title.isBlank() ? "" : song.artist);
    }

    /** The connection is gone, and with it what the server knew. */
    static void forget() {
        toldTitle = "";
    }

    private static void start() {
        Tunnel.start("music", () -> {
            try {
                Process process = new ProcessBuilder(command()).redirectError(ProcessBuilder.Redirect.DISCARD).start();
                helper = process;
                try (BufferedReader from = new BufferedReader(new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8))) {
                    for (String line = from.readLine(); line != null; line = from.readLine()) {
                        read(GSON.fromJson(line, Message.class));
                    }
                } finally {
                    process.destroy();
                }
            } catch (IOException | JsonSyntaxException e) {
                LOG.debug("Music: {}", e.toString());
            } finally {
                helper = null;
                now = null;
                sources = List.of();
            }
        });
    }

    private static void read(Message message) {
        if (message == null || message.t == null) {
            return;
        }
        if (message.t.equals("now")) {
            Song song = message.now;
            if (song != null) {
                song.told = System.nanoTime();
                Song old = now;
                if (old == null || !old.title.equals(song.title)) {
                    LOG.info("Music: {} plays {}", song.app, song.title.isEmpty() ? "something" : "a song");
                }
            }
            now = song;
            sources = message.players == null ? List.of() : message.players;
        } else if (message.t.equals("cover") && message.of != null && message.data != null) {
            byte[] data = Base64.getDecoder().decode(message.data);
            if (data.length != COVER * COVER * 3) {
                pictureOf = "";
                return;
            }
            int[] colors = new int[COVER * COVER];
            for (int i = 0; i < colors.length; i++) {
                colors[i] = (data[i * 3] & 255) << 16 | (data[i * 3 + 1] & 255) << 8 | data[i * 3 + 2] & 255;
            }
            PICTURE.set(colors);
            pictureOf = message.of;
        }
    }

    /** Before each frame, on the game's own thread. */
    static void frame() {
        int[] colors = PICTURE.getAndSet(null);
        if (colors != null) {
            uploaded = pictureOf;
            Compat.upload(SLOT, colors, COVER, COVER);
        }
    }

    /** See `order` in music.py. */
    static void order(String what, JsonPrimitive value) {
        Process running = helper;
        if (running == null) {
            return;
        }
        JsonObject order = new JsonObject();
        order.addProperty("do", what);
        if (value != null) {
            order.add("value", value);
        }
        try {
            OutputStream to = running.getOutputStream(); // short lines, so this never waits
            to.write((GSON.toJson(order) + "\n").getBytes(StandardCharsets.UTF_8));
            to.flush();
        } catch (IOException e) {
            LOG.debug("Music: {}", e.toString()); // it is over; the reader notices too
        }
    }

    static String clock(long milliseconds) {
        long s = milliseconds / 1000;
        return s >= 3600 ? String.format(Locale.ROOT, "%d:%02d:%02d", s / 3600, s / 60 % 60, s % 60)
                : String.format(Locale.ROOT, "%d:%02d", s / 60, s % 60);
    }

    static void drawCover(Canvas g, Song song, int x, int y, int size) {
        if (song != null && !song.cover.isEmpty() && song.cover.equals(pictureOf) && song.cover.equals(uploaded)) {
            g.picture(SLOT, x, y, size, size);
        } else {
            g.fill(x, y, x + size, y + size, Settings.theme.button());
            Icons.NOTE.drawIn(g, x, y, size, size, Settings.theme.quietText());
        }
    }

    static boolean onHud(boolean example) {
        return example || now != null && (now.playing || System.nanoTime() - played < PAUSED && played != 0);
    }

    static void drawHud(Canvas g, Font font, int x, int y, boolean shadow) {
        Theme theme = Settings.theme;
        Song song = now;
        g.fill(x, y, x + HUD_W, y + HUD_H, theme.hudBack());
        drawCover(g, song, x + 3, y + 3, 22);
        int left = x + 29;
        int room = HUD_W - 32;
        g.text(font, font.plainSubstrByWidth(song == null ? "Music" : song.title, room), left, y + 3, theme.hudText(), shadow);
        String second = song == null ? "" : song.artist.isEmpty() ? song.app : song.artist;
        boolean paused = song != null && !song.playing;
        if (paused) {
            Icons.PAUSE.draw(g, x + HUD_W - 12, y + 12, theme.accent());
        }
        g.text(font, font.plainSubstrByWidth(second, room - (paused ? 12 : 0)), left, y + 13, theme.hudText(), shadow);
        if (song != null && song.length > 0) {
            g.fill(left, y + 24, left + room, y + 25, 0x60FFFFFF);
            g.fill(left, y + 24, left + (int) (room * song.time() / song.length), y + 25, theme.accent());
        }
    }
}
