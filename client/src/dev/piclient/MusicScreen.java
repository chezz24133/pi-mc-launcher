package dev.piclient;

import com.google.gson.JsonPrimitive;
import com.mojang.blaze3d.platform.InputConstants;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;

/** The buttons for what plays on your phone or computer. */
public final class MusicScreen extends BaseScreen {
    private static final int W = 260;
    private static final int H = 164;
    private static final int ROW = 17;
    private static final int COVER = 64;
    private static final int BAR = 12; // the height you can click
    private static final long EVERY = 100_000_000L; // between two orders while you drag

    private enum Slider { SEEK, VOLUME }

    /** An icon that you can press. */
    private record Press(int x, int y, int w, int h, Icons icon, boolean lit, boolean works, String about, String order) {
        boolean has(double mx, double my) {
            return works && mx >= x && mx < x + w && my >= y && my < y + h;
        }
    }

    private Slider held;
    private float heldAt;
    private long ordered;

    public MusicScreen() {
        super("Music");
    }

    private int left() {
        return (width - W) / 2 + 8;
    }

    /** Who in your party shares what they hear. */
    private List<Friends.Person> others() {
        return Friends.state.party.stream().filter(p -> p.song != null && !p.id.equals(Friends.me)).limit(Math.clamp((height - H - 8) / ROW, 0, 4)).toList();
    }

    private int tall() {
        int rows = others().size();
        return H + (rows == 0 ? 0 : rows * ROW + 4);
    }

    /** They put a song onto a screen in the world. */
    private List<Button> screenButtons() {
        List<Button> list = new ArrayList<>();
        if (minecraft.player == null || !Video.possible()) {
            return list;
        }
        String host = Queue.host(minecraft);
        String about = !host.isEmpty() ? "After what " + Shared.name(host) + " plays" : Video.on() && Video.owner().isEmpty() ? "After what your screen plays" : "On your screen, from YouTube";
        String label = !host.isEmpty() || Video.on() && Video.owner().isEmpty() ? "Add to queue" : "Play on screen";
        int w = font.width(label) + 12;
        int right = left() + inner();
        Music.Song song = Music.now();
        if (song != null && !song.title.isBlank()) {
            Button other = players();
            list.add(new Button((other == null ? right : other.x() - 4) - w, top() + 4, w, 14, label, false, about, () -> Queue.play(minecraft, song.title, song.artist)));
        }
        List<Friends.Person> others = others();
        for (int i = 0; i < others.size(); i++) {
            Friends.Song theirs = others.get(i).song;
            list.add(new Button(right - w, top() + H + i * ROW, w, 14, label, false, about, () -> Queue.play(minecraft, theirs.title, theirs.artist)));
        }
        return list;
    }

    private String drawOthers(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        String about = "";
        int room = inner();
        for (Button b : screenButtons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            about = hover ? b.about() : about;
            room = inner() - b.w() - 6;
        }
        List<Friends.Person> others = others();
        for (int i = 0; i < others.size(); i++) {
            Friends.Person p = others.get(i);
            String text = p.name + ": " + p.song.title + (p.song.artist.isEmpty() ? "" : ", " + p.song.artist);
            g.text(font, font.plainSubstrByWidth(text, room), left(), top() + H + i * ROW + 3, theme.text(), false);
        }
        return about;
    }

    private int top() {
        return (height - tall()) / 2;
    }

    private int inner() {
        return W - 16;
    }

    /** {x, y, width} */
    private int[] bar(Slider slider) {
        return slider == Slider.SEEK ? new int[] {left() + 36, top() + 90, inner() - 72} : new int[] {left() + 24, top() + 130, inner() - 58};
    }

    private List<Press> presses(Music.Song song) {
        List<Press> list = new ArrayList<>();
        int middle = left() + inner() / 2;
        int y = top() + 104;
        list.add(new Press(middle - 12, y - 1, 24, 20, song.playing ? Icons.PAUSE : Icons.PLAY, true, true, song.playing ? "Pause (Space)" : "Play (Space)", "toggle"));
        list.add(new Press(middle - 38, y, 22, 18, Icons.PREVIOUS, false, song.previous, "Previous (Left)", "previous"));
        list.add(new Press(middle + 16, y, 22, 18, Icons.NEXT, false, song.next, "Next (Right)", "next"));
        if (song.shuffle != null) {
            list.add(new Press(middle - 66, y, 22, 18, Icons.SHUFFLE, song.shuffle, true, "Shuffle: " + (song.shuffle ? "on" : "off"), "shuffle"));
        }
        if (song.repeat != null) {
            boolean one = song.repeat.equals("Track");
            boolean on = !song.repeat.equals("None");
            list.add(new Press(middle + 44, y, 22, 18, one ? Icons.REPEAT_ONE : Icons.REPEAT, on, true,
                    "Repeat: " + (one ? "this song" : on ? "all" : "off"), "repeat"));
        }
        if (song.volume >= 0) {
            list.add(new Press(left(), top() + 127, 20, 18, Icons.volume(volume(song)), false, true, song.volume > 0 ? "Mute (M)" : "Sound on (M)", "mute"));
        }
        return list;
    }

    private Button players() {
        List<Music.Source> all = Music.sources();
        if (all.size() < 2) {
            return null;
        }
        String label = "Other player";
        int w = font.width(label) + 12;
        return new Button(left() + inner() - w, top() + 4, w, 14, label, false, "There are " + all.size() + " players", () -> {
            Music.Song song = Music.now();
            int at = 0;
            for (int i = 0; i < all.size(); i++) {
                at = song != null && all.get(i).id.equals(song.id) ? i : at;
            }
            Music.order("pick", new JsonPrimitive(all.get((at + 1) % all.size()).id));
        });
    }

    private float volume(Music.Song song) {
        return held == Slider.VOLUME ? heldAt : song.volume;
    }

    private void drawBar(Canvas g, Slider slider, float part, boolean works, boolean hover) {
        Theme theme = Settings.theme;
        int[] b = bar(slider);
        int full = Math.round(b[2] * Math.clamp(part, 0f, 1f));
        int y = b[1] + BAR / 2 - 1;
        g.fill(b[0], y, b[0] + b[2], y + 3, theme.switchOff());
        g.fill(b[0], y, b[0] + full, y + 3, theme.accent());
        if (works) {
            int half = hover || held == slider ? 3 : 2;
            g.fill(b[0] + full - half, y + 1 - half, b[0] + full + half, y + 2 + half, theme.text());
        }
    }

    private boolean over(Slider slider, double mx, double my) {
        int[] b = bar(slider);
        Music.Song song = Music.now();
        return song != null && (slider == Slider.SEEK ? song.seek : song.volume >= 0)
                && mx >= b[0] - 3 && mx < b[0] + b[2] + 3 && my >= b[1] && my < b[1] + BAR;
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        int x = left();
        int y = top();
        g.fill(x - 8, y, x - 8 + W, y + tall(), theme.panel());
        g.outline(x - 8, y, W, tall(), theme.border());
        String about = drawOthers(g, mx, my);
        g.text(font, "Music", x, y + 7, theme.accent(), false);
        Music.Song song = Music.now();
        if (song == null) {
            Icons.NOTE.drawIn(g, x, y + 40, inner(), 20, theme.quietText());
            String[] lines = Music.possible()
                    ? System.getProperty("os.name", "").startsWith("Windows")
                            ? new String[] {"Nothing is playing", "Play something on this computer, for", "example in Spotify or your browser"}
                            : new String[] {"Nothing is playing", "Play something on this computer, or on a", "phone that is connected with KDE Connect"}
                    : new String[] {"Not available", "This needs a start with", "PiMC Launcher 1.19 or newer"};
            for (int i = 0; i < lines.length; i++) {
                g.text(font, lines[i], x + (inner() - font.width(lines[i])) / 2, y + 70 + i * 12 + (i > 0 ? 4 : 0), i == 0 ? theme.text() : theme.quietText(), false);
            }
            return;
        }
        Button other = players();
        if (other != null) {
            other.draw(g, font, other.has(mx, my));
            about = other.has(mx, my) ? other.about() : about;
        }
        Music.drawCover(g, song, x, y + 22, COVER);
        int wx = x + COVER + 8;
        int room = inner() - COVER - 8;
        g.text(font, font.plainSubstrByWidth(song.title, room), wx, y + 26, theme.text(), false);
        g.text(font, font.plainSubstrByWidth(song.artist, room), wx, y + 38, theme.quietText(), false);
        g.text(font, font.plainSubstrByWidth(song.album, room), wx, y + 50, theme.quietText(), false);
        int lineX = wx;
        if (!song.phone.isEmpty()) {
            Icons.PHONE.draw(g, wx, y + 74, theme.quietText());
            lineX += 10;
        }
        int right = x + inner();
        if (song.battery >= 0) {
            String percent = song.battery + "%";
            right -= font.width(percent);
            g.text(font, percent, right, y + 75, theme.quietText(), false);
            right -= 20;
            Icons.battery(g, right, y + 75, song.battery, song.charging, theme.quietText());
            right -= 4;
        }
        g.text(font, font.plainSubstrByWidth(song.phone.isEmpty() ? song.app : song.phone, right - lineX), lineX, y + 75, theme.quietText(), false);

        long time = held == Slider.SEEK ? (long) (heldAt * song.length) : song.time();
        g.text(font, Music.clock(time), x, y + 92, theme.quietText(), false);
        if (song.length > 0) {
            String length = Music.clock(song.length);
            g.text(font, length, x + inner() - font.width(length), y + 92, theme.quietText(), false);
            drawBar(g, Slider.SEEK, (float) time / song.length, song.seek, over(Slider.SEEK, mx, my));
        }
        for (Press p : presses(song)) {
            boolean hover = p.has(mx, my);
            g.fill(p.x, p.y, p.x + p.w, p.y + p.h, p.lit ? theme.selected() : hover ? theme.hover() : theme.button());
            p.icon.drawIn(g, p.x, p.y, p.w, p.h, p.works ? theme.text() : theme.switchOff());
            about = hover ? p.about : about;
        }
        if (song.volume >= 0) {
            drawBar(g, Slider.VOLUME, volume(song), true, over(Slider.VOLUME, mx, my));
            String percent = Math.round(volume(song) * 100) + "%";
            g.text(font, percent, x + inner() - font.width(percent), y + 132, theme.quietText(), false);
        }
        g.text(font, font.plainSubstrByWidth(about.isEmpty() ? song.app + (song.phone.isEmpty() ? "" : " on " + song.phone) : about, inner()), x, y + H - 13,
                theme.quietText(), false);
    }

    private void drag(double mx, boolean last) {
        int[] b = bar(held);
        heldAt = (float) Math.clamp((mx - b[0]) / b[2], 0, 1);
        Music.Song song = Music.now();
        if (song == null) {
            return;
        }
        if (held == Slider.SEEK) {
            if (last) { // jumping around while you still drag would sound awful
                Music.order("seek", new JsonPrimitive((long) (heldAt * song.length)));
                song.at = (long) (heldAt * song.length);
                song.told = System.nanoTime();
            }
        } else if (last || System.nanoTime() - ordered > EVERY) {
            ordered = System.nanoTime();
            song.volume = heldAt;
            Music.order("volume", new JsonPrimitive(heldAt));
        }
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        Music.Song song = Music.now();
        if (event.button() == InputConstants.MOUSE_BUTTON_LEFT) {
            for (Button b : screenButtons()) {
                if (b.has(event.x(), event.y())) {
                    b.click().run();
                    return true;
                }
            }
        }
        if (event.button() == InputConstants.MOUSE_BUTTON_LEFT && song != null) {
            for (Slider slider : Slider.values()) {
                if (over(slider, event.x(), event.y())) {
                    held = slider;
                    drag(event.x(), false);
                    return true;
                }
            }
            for (Press p : presses(song)) {
                if (p.has(event.x(), event.y())) {
                    Music.order(p.order, null);
                    return true;
                }
            }
            Button other = players();
            if (other != null && other.has(event.x(), event.y())) {
                other.click().run();
                return true;
            }
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean mouseDragged(MouseButtonEvent event, double dx, double dy) {
        if (held != null) {
            drag(event.x(), false);
            return true;
        }
        return super.mouseDragged(event, dx, dy);
    }

    @Override
    public boolean mouseReleased(MouseButtonEvent event) {
        if (held != null) {
            drag(event.x(), true);
            held = null;
            return true;
        }
        return super.mouseReleased(event);
    }

    private void louder(float step) {
        Music.Song song = Music.now();
        if (song != null && song.volume >= 0) {
            song.volume = Math.clamp(song.volume + step, 0f, 1f);
            Music.order("volume", new JsonPrimitive(song.volume));
        }
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double dx, double dy) {
        louder((float) Math.signum(dy) * 0.05f);
        return true;
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        int key = event.key();
        if (key == Settings.musicKey) {
            onClose();
        } else if (key == InputConstants.KEY_SPACE) {
            Music.order("toggle", null);
        } else if (key == InputConstants.KEY_LEFT) {
            Music.order("previous", null);
        } else if (key == InputConstants.KEY_RIGHT) {
            Music.order("next", null);
        } else if (key == InputConstants.KEY_UP) {
            louder(0.05f);
        } else if (key == InputConstants.KEY_DOWN) {
            louder(-0.05f);
        } else if (key == InputConstants.KEY_M) {
            Music.order("mute", null);
        } else {
            return super.keyPressed(event);
        }
        return true;
    }
}
