package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;

/** Pick an emote. The ones you marked are on the first page and on the number keys. */
public final class EmoteScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final int GAP = 4;
    private static final int COLUMNS = 3;
    private static final String[] TABS = {"Favorites", "Dances", "Tricks", "Moods", "Added"};

    private static final int ADDED = TABS.length - 1;
    private static final int CROSS = 14; // how wide the x of an added one is

    private static int tab;
    private int scroll;
    private String deleting = ""; // asked about once already

    public EmoteScreen() {
        super("Emotes");
    }

    @Override
    protected void init() {
        Added.refresh(minecraft);
    }

    static void showAdded() {
        tab = ADDED;
    }

    private int panelW() {
        return Math.min(width - 8, 320);
    }

    private int panelH() {
        return Math.min(height - 8, 210);
    }

    private int left() {
        return (width - panelW()) / 2 + 8;
    }

    private int top() {
        return (height - panelH()) / 2;
    }

    private static List<Emote> emotes() {
        return tab > 0 ? Emote.of(Emote.Kind.values()[tab - 1])
                : Settings.EMOTES.stream().filter(Emote.ALL::containsKey).map(Emote.ALL::get).toList();
    }

    private int visibleRows() {
        return Math.max(1, (panelH() - 66) / (ROW + 2));
    }

    private Button button(Emote e, int index) {
        int w = (panelW() - 16 - (COLUMNS - 1) * GAP) / COLUMNS;
        int number = Settings.EMOTES.indexOf(e.id()) + 1;
        boolean added = tab == ADDED;
        if (e.id().equals(deleting)) {
            return new Button(left() + index % COLUMNS * (w + GAP), top() + 48 + (index / COLUMNS - scroll) * (ROW + 2), w, ROW,
                    "Delete it?", true, "Click the x again to delete it", () -> deleting = "");
        }
        String label = number > 0 && number < 10 ? number + "  " + e.title() : e.title();
        String about = number > 0 ? "Right click: take it out of your favorites" : "Right click: add it to your favorites";
        return new Button(left() + index % COLUMNS * (w + GAP), top() + 48 + (index / COLUMNS - scroll) * (ROW + 2), w, ROW,
                font.plainSubstrByWidth(label, w - 4 - (added ? 2 * CROSS : 0)), tab > 0 && number > 0, about, () -> play(e));
    }

    private List<Button> tabs() {
        List<Button> list = new ArrayList<>();
        int w = (panelW() - 16 - (TABS.length - 1) * GAP) / TABS.length;
        for (int i = 0; i < TABS.length; i++) {
            int to = i;
            list.add(new Button(left() + i * (w + GAP), top() + 22, w, ROW, TABS[i], i == tab, "", () -> {
                tab = to;
                scroll = 0;
                deleting = "";
            }));
        }
        list.add(new Button(left() + panelW() - 16 - 70, top() + panelH() - 20, 70, 16, "Add emote", tab == ADDED, "Your own, from a .piemote file",
                () -> Compat.setScreen(minecraft, new AddEmoteScreen())));
        return list;
    }

    private boolean onCross(Button b, double mx, double my) {
        return tab == ADDED && b.has(mx, my) && mx >= b.x() + b.w() - CROSS;
    }

    private void cross(Emote e) {
        if (e.id().equals(deleting)) {
            Added.delete(e.id());
            deleting = "";
        } else {
            deleting = e.id();
        }
    }

    private boolean shows(int index) {
        return index / COLUMNS >= scroll && index / COLUMNS < scroll + visibleRows();
    }

    private void play(Emote e) {
        Compat.setScreen(minecraft, null);
        Emotes.start(minecraft, e);
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        if (minecraft.level == null) {
            g.fill(0, 0, width, height, 0x70000000);
        }
        int x = left();
        int bottom = top() + panelH();
        g.fill(x - 8, top(), x - 8 + panelW(), bottom, theme.panel());
        g.outline(x - 8, top(), panelW(), panelH(), theme.border());
        g.text(font, "Emotes", x, top() + 7, theme.accent(), false);
        String seen = minecraft.level == null && Friends.connected() ? "Your party sees them" : !Friends.connected() ? Home.on() ? "Players at home see them" : "Only you see them until Friends is on" : Feature.PEERS.on() ? "Everyone here with Pi Client sees them" : "Only you see them";
        g.text(font, seen, x + panelW() - 16 - font.width(seen), top() + 7, theme.quietText(), false);
        String about = minecraft.level == null ? "Number keys: favorites" : "Number keys: favorites. Move to stop";
        for (Button b : tabs()) {
            b.draw(g, font, b.has(mx, my));
            about = b.has(mx, my) && !b.about().isEmpty() ? b.about() : about;
        }
        List<Emote> emotes = emotes();
        int rows = (emotes.size() + COLUMNS - 1) / COLUMNS;
        scroll = Math.clamp(scroll, 0, Math.max(0, rows - visibleRows()));
        for (int i = 0; i < emotes.size(); i++) {
            if (shows(i)) {
                Button b = button(emotes.get(i), i);
                boolean hover = b.has(mx, my);
                b.draw(g, font, hover);
                about = hover ? b.about() : about;
                if (tab == ADDED) {
                    boolean on = onCross(b, mx, my);
                    g.text(font, "x", b.x() + b.w() - 9, b.y() + 5, on ? 0xFFFF6B6B : theme.quietText(), false);
                    about = on && deleting.isEmpty() ? "Delete it" : about;
                }
            }
        }
        if (emotes.isEmpty()) {
            g.text(font, tab == ADDED ? "Make your own emotes, or add those of friends" : "Right click an emote to keep it here", x, top() + 53, theme.quietText(), false);
        }
        if (rows > visibleRows()) {
            int track = visibleRows() * (ROW + 2) - 2;
            int bar = track * visibleRows() / rows;
            int barY = top() + 48 + (track - bar) * scroll / (rows - visibleRows());
            g.fill(x + panelW() - 14, barY, x + panelW() - 11, barY + bar, theme.accent());
        }
        g.text(font, font.plainSubstrByWidth(about, panelW() - 16 - 74), x, bottom - 15, theme.quietText(), false);
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double dx, double dy) {
        scroll -= (int) Math.signum(dy); // kept in range while drawing
        return true;
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        boolean left = event.button() == InputConstants.MOUSE_BUTTON_LEFT;
        for (Button b : tabs()) {
            if (left && b.has(event.x(), event.y())) {
                b.click().run();
                return true;
            }
        }
        List<Emote> emotes = emotes();
        for (int i = 0; i < emotes.size(); i++) {
            Emote e = emotes.get(i);
            if (shows(i) && button(e, i).has(event.x(), event.y())) {
                if (left && onCross(button(e, i), event.x(), event.y())) {
                    cross(e);
                } else if (left && e.id().equals(deleting)) {
                    deleting = "";
                } else if (left) {
                    play(e);
                } else if (event.button() == InputConstants.MOUSE_BUTTON_RIGHT && !Settings.EMOTES.remove(e.id())) {
                    Settings.EMOTES.add(e.id());
                }
                return true;
            }
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        if (event.key() == Settings.emoteKey) {
            onClose();
            return true;
        }
        String name = Compat.key(event.key()).getName(); // the numbers of keys differ between versions
        int number = name.matches("key\\.keyboard\\.[1-9]") ? Character.digit(name.charAt(name.length() - 1), 10) : 0;
        List<Emote> favorites = Settings.EMOTES.stream().filter(Emote.ALL::containsKey).map(Emote.ALL::get).toList();
        if (number > 0 && number <= favorites.size()) {
            play(favorites.get(number - 1));
            return true;
        }
        return super.keyPressed(event);
    }
}
