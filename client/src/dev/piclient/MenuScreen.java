package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import net.minecraft.client.input.CharacterEvent;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;

/** The Pi Client menu: tabs at the top, a switch for each feature below. */
public final class MenuScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final int GAP = 4;
    private static final Set<Feature> BALANCED = EnumSet.of(
            Feature.NO_CLOUDS, Feature.NO_SHADOWS, Feature.NEAR_ENTITIES, Feature.NEAR_BLOCKS, Feature.IDLE_FPS);
    private static Feature.Tab tab = Feature.Tab.HUD;
    private int scroll; // rows

    private enum Wait { NOTHING, MENU_KEY, ZOOM_KEY, PLACE_KEY, EMOTE_KEY, CALL_KEY, MUSIC_KEY, LOOK_KEY, LIMP_KEY, PING_KEY, SHARE_KEY, CLIP_KEY, FEATURE_KEY }

    private Wait waitingFor = Wait.NOTHING;
    private Feature keyFor;
    private Places.Place naming;
    private String name = "";
    private Places.Place deleting;

    public MenuScreen() {
        super("Pi Client");
        Settings.menuSeen = true;
    }

    static String keyName(int key) {
        return Compat.key(key).getDisplayName().getString();
    }

    private int panelW() {
        return Math.min(width - 8, 320);
    }

    private int panelH() {
        return Math.min(height - 8, 210);
    }

    private List<Button> buttons() {
        List<Button> list = new ArrayList<>();
        int w = panelW() - 16;
        int x = (width - w) / 2;
        int y = (height - panelH()) / 2 + 22;
        int third = (w - 2 * GAP) / 3;
        int half = (w - GAP) / 2;
        int words = 0;
        for (Feature.Tab t : Feature.Tab.values()) {
            words += font.width(t.title);
        }
        int tabs = Feature.Tab.values().length;
        int padding = (w - (tabs - 1) * GAP - words) / tabs; // the same around each title
        int tabX = x;
        for (Feature.Tab t : Feature.Tab.values()) {
            int tabW = t.ordinal() == tabs - 1 ? x + w - tabX : font.width(t.title) + padding;
            list.add(new Button(tabX, y, tabW, ROW, t.title, t == tab, "", () -> {
                tab = t;
                scroll = 0;
            }));
            tabX += tabW + GAP;
        }
        y += ROW + 8;
        scroll = Math.clamp(scroll, 0, Math.max(0, rows() - visibleRows()));
        int i = -2 * scroll;
        for (Feature f : Feature.values()) {
            if (f.tab == tab) {
                if (visible(i)) {
                    list.add(new Button(x + i % 2 * (half + GAP), y + i / 2 * (ROW + 2), half, ROW, label(f), true, f, 0, f.on(), f.about,
                            () -> f.set(!f.on())));
                }
                i++;
            }
        }
        if (tab == Feature.Tab.LOOK) {
            for (Theme t : Theme.values()) {
                if (visible(i)) {
                    list.add(new Button(x + i % 2 * (half + GAP), y + i / 2 * (ROW + 2), half, ROW, t.title, false, null, t.accent(),
                            t == Settings.theme, "The colors of the menu and the HUD", () -> Settings.theme = t));
                }
                i++;
            }
        }
        if (tab == Feature.Tab.PLACES) {
            for (Places.Place place : Places.here()) {
                if (visible(i)) {
                    addPlace(list, place, x, y + i / 2 * (ROW + 2), w);
                }
                i += 2;
            }
        }
        y = (height + panelH()) / 2 - 36;
        switch (tab) {
            case HUD -> {
                int quarter = (w - 3 * GAP) / 4;
                list.add(new Button(x, y, quarter, ROW, "Move HUD…", false, minecraft.player == null ? "Only while you play" : "Drag each part where you want it", () -> {
                    if (minecraft.player != null) {
                        Compat.setScreen(minecraft, new MoveHudScreen());
                    }
                }));
                list.add(new Button(x + quarter + GAP, y, quarter, ROW, "Size: " + Settings.hudSize + "%", false,
                        "How big the HUD is", () -> Settings.hudSize = after(Settings.HUD_SIZES, Settings.hudSize)));
                list.add(new Button(x + 2 * (quarter + GAP), y, quarter, ROW, "Reset layout", false, "Put every part back",
                        Settings.POSITIONS::clear));
                boolean own = HudPresets.own();
                list.add(new Button(x + 3 * (quarter + GAP), y, quarter, ROW, own ? "This world" : "All worlds", own,
                        !HudPresets.possible(minecraft) ? "Only while you play"
                                : own ? "The HUD and theme are only for here. Click for the usual ones" : "Click to give this world or server its own HUD and theme",
                        () -> HudPresets.toggle(minecraft)));
            }
            case LOOK -> {
                list.add(new Button(x, y - ROW - 2, third, ROW, "Shape: " + Crosshair.SHAPES[Settings.crosshairShape], false,
                        "The shape of your own crosshair",
                        () -> Settings.crosshairShape = (Settings.crosshairShape + 1) % Crosshair.SHAPES.length));
                list.add(new Button(x + third + GAP, y - ROW - 2, third, ROW, "Size: " + Settings.crosshairSize, false,
                        "How big your own crosshair is",
                        () -> Settings.crosshairSize = after(Crosshair.SIZES, Settings.crosshairSize)));
                list.add(new Button(x + 2 * (third + GAP), y - ROW - 2, third, ROW, "Color: " + Crosshair.COLOR_NAMES[Settings.crosshairColor],
                        false, "The color of your own crosshair",
                        () -> Settings.crosshairColor = (Settings.crosshairColor + 1) % Crosshair.COLOR_NAMES.length));
                list.add(new Button(x, y, third, ROW, "Glow: " + Bloom.STRENGTHS[Settings.bloomStrength], false,
                        "How strong the bloom is",
                        () -> Settings.bloomStrength = (Settings.bloomStrength + 1) % Bloom.STRENGTHS.length));
                list.add(new Button(x + third + GAP, y, third, ROW, "Reach: " + Bloom.SPREADS[Settings.bloomSpread], false,
                        "How far the bloom reaches",
                        () -> Settings.bloomSpread = (Settings.bloomSpread + 1) % Bloom.SPREADS.length));
                list.add(new Button(x + 2 * (third + GAP), y, third, ROW, "Glows: " + Bloom.STARTS[Settings.bloomStart], false,
                        "How bright something has to be to glow",
                        () -> Settings.bloomStart = (Settings.bloomStart + 1) % Bloom.STARTS.length));
            }
            case CLIENT -> {
                int fifth = (w - 4 * GAP) / 5;
                int up = y - ROW - 2;
                int step = fifth + GAP;
                list.add(keyButton(x, up, fifth, "Menu", Wait.MENU_KEY, Settings.menuKey, "The key for this menu."));
                list.add(keyButton(x + step, up, fifth, "Zoom", Wait.ZOOM_KEY, Settings.zoomKey, "The key to zoom."));
                list.add(keyButton(x + 2 * step, up, fifth, "Emotes", Wait.EMOTE_KEY, Settings.emoteKey, "The key to pick an emote."));
                list.add(keyButton(x + 3 * step, up, fifth, "Look", Wait.LOOK_KEY, Settings.lookKey, "Hold it to look around without turning."));
                list.add(keyButton(x + 4 * step, up, fifth, "Mark", Wait.PING_KEY, Settings.pingKey, "Marks what you look at for your party. Twice: danger."));
                int sixth = (w - 5 * GAP) / 6;
                int pace = sixth + GAP;
                list.add(keyButton(x, y, sixth, "Call", Wait.CALL_KEY, Settings.callKey, "The key for calls, cameras and screens."));
                list.add(keyButton(x + pace, y, sixth, "Music", Wait.MUSIC_KEY, Settings.musicKey, "The key for the music on your phone or computer."));
                list.add(keyButton(x + 2 * pace, y, sixth, "Limp", Wait.LIMP_KEY, Settings.limpKey, "Go limp like a ragdoll, and get up again."));
                list.add(keyButton(x + 3 * pace, y, sixth, "Show", Wait.SHARE_KEY, Settings.shareKey, "Shows your party a picture of what you see."));
                list.add(keyButton(x + 4 * pace, y, sixth, "Clip", Wait.CLIP_KEY, Settings.clipKey, "Saves the last 30 seconds if Replay is on. Then shows your clips."));
                list.add(new Button(x + 5 * pace, y, sixth, ROW, "Loading…", false, "Choose the animation of the loading screen. Now: " + Loading.style().title,
                        () -> Compat.setScreen(minecraft, new LoadingStylesScreen(this))));
            }
            case PLACES -> {
                list.add(new Button(x, y, half, ROW, "Save this place", false, "Only you can see it. It stays on this computer", () -> {
                    if (minecraft.player == null) {
                        return;
                    }
                    startNaming(Places.add(minecraft));
                    scroll = 0;
                }));
                list.add(new Button(x + half + GAP, y, half, ROW,
                        waitingFor == Wait.PLACE_KEY ? "Press a key…" : "Key to save: " + (Settings.placeKey == 0 ? "none" : keyName(Settings.placeKey)),
                        waitingFor == Wait.PLACE_KEY, "Click, then press the new key. Backspace for none", () -> waitingFor = Wait.PLACE_KEY));
            }
            case PERFORMANCE -> {
                list.add(new Button(x, y, third, ROW, "Best looks", false, "Everything is drawn", () -> preset(EnumSet.of(Feature.IDLE_FPS))));
                list.add(new Button(x + third + GAP, y, third, ROW, "Balanced", false, "Skips what you'll hardly miss", () -> preset(BALANCED)));
                list.add(new Button(x + 2 * (third + GAP), y, third, ROW, "Most FPS", false, "Skips everything it can",
                        () -> preset(EnumSet.allOf(Feature.class))));
            }
            case TUNE -> {
                list.add(new Button(x, y - ROW - 2, third, ROW, "Mode: " + Settings.mode.title, false, Settings.mode.about,
                        () -> Settings.mode = Tuner.Mode.values()[(Settings.mode.ordinal() + 1) % Tuner.Mode.values().length]));
                list.add(new Button(x + third + GAP, y - ROW - 2, third, ROW, "Goal: " + Settings.goal + " FPS", false,
                        "Tuning stops when the game is this fast", () -> Settings.goal = after(Tuner.GOALS, Settings.goal)));
                list.add(new Button(x + 2 * (third + GAP), y - ROW - 2, third, ROW, "3D: " + Settings.resolution + "%", false,
                        Compat.canScale() ? "Fewer pixels for the world. HUD and menus stay sharp" : "Not possible with your shader, VR or LOD mod",
                        () -> Settings.resolution = Compat.canScale() ? lower(Settings.resolution) : 100));
                list.add(new Button(x, y, third, ROW, "Benchmark", false, "Measures 20 seconds. Also saves a report", () -> {
                    if (minecraft.player != null) {
                        Compat.setScreen(minecraft, null);
                        Benchmark.start(minecraft);
                    }
                }));
                list.add(new Button(x + third + GAP, y, third, ROW, "Find the best", false,
                        "Tests each change here and keeps what helps", () -> {
                    if (minecraft.player != null) {
                        Compat.setScreen(minecraft, null);
                        Tuner.findBest(minecraft);
                    }
                }));
                list.add(new Button(x + 2 * (third + GAP), y, third, ROW, "Undo tuning", false,
                        Settings.TUNED.isEmpty() ? "Nothing was changed by tuning" : "Takes back " + Settings.TUNED.size() + " changes made by tuning",
                        () -> Tuner.undoAll(minecraft)));
            }
        }
        return list;
    }

    private String label(Feature f) {
        if (waitingFor == Wait.FEATURE_KEY && keyFor == f) {
            return "Press a key…";
        }
        Integer key = Settings.KEYS.get(f);
        return key == null ? f.title : f.title + " [" + keyName(key) + "]";
    }

    private void addPlace(List<Button> list, Places.Place place, int x, int y, int w) {
        int nameW = w - 20 - 50 - 46 - 3 * GAP;
        String at = "At " + place.x + " " + place.y + " " + place.z + ". Click to show or hide it";
        String label = place == naming ? name + "_" : place.name + "  " + place.where(minecraft);
        list.add(new Button(x, y, nameW, ROW, label, true, null, 0, place.shown, at, () -> Places.toggle(place)));
        x += nameW + GAP;
        list.add(new Button(x, y, 20, ROW, "", false, null, place.rgb(), false, "Change the color", () -> Places.nextColor(place)));
        x += 20 + GAP;
        boolean done = place == naming; // the click itself already ends it
        list.add(new Button(x, y, 50, ROW, done ? "Done" : "Rename", done, "Type a name, then press Enter", () -> {
            if (!done) {
                startNaming(place);
            }
        }));
        x += 50 + GAP;
        list.add(new Button(x, y, 46, ROW, place == deleting ? "Sure?" : "Delete", place == deleting, "Click twice to delete it", () -> {
            if (deleting == place) {
                Places.remove(place);
                deleting = null;
            } else {
                deleting = place;
            }
        }));
    }

    private void startNaming(Places.Place place) {
        naming = place;
        name = place.name;
        Compat.setTyping(minecraft, this, true);
    }

    private void stopNaming(boolean keep) {
        if (naming != null) {
            if (keep) {
                Places.rename(naming, name);
            }
            naming = null;
            Compat.setTyping(minecraft, this, false);
        }
    }

    private static int after(int[] values, int now) {
        for (int value : values) {
            if (value > now) {
                return value;
            }
        }
        return values[0];
    }

    private static int lower(int resolution) {
        for (int value : Settings.RESOLUTIONS) {
            if (value < resolution) {
                return value;
            }
        }
        return Settings.RESOLUTIONS[0];
    }

    /** What the monitor sees right now, the last benchmark and what tuning did. */
    private List<String> tuneLines() {
        List<String> lines = new ArrayList<>();
        Monitor.Stats s = Monitor.latest();
        if (s == null) {
            return lines;
        }
        lines.add(String.format(Locale.ROOT, "%.0f FPS, %.1f ms per frame, slowest %.0f ms", s.fps(), s.frameMs(), s.worstMs()));
        lines.add(String.format(Locale.ROOT, "Main thread %.0f%%, graphics %s, memory %d MB", s.render(),
                s.gpu() < 0 ? "not known" : Math.round(s.gpu()) + "%", s.heapMb()));
        Monitor.Health health = Monitor.health();
        String heat = health.celsius() < 0 ? "" : ", " + health.celsius() + " degrees" + (health.slowed() ? ": too hot, slowed down!" : "");
        lines.add(health.lowPower() ? "The power supply is too weak!" : Tuner.limit(minecraft, s).text + heat);
        Tweak next = Settings.mode == Tuner.Mode.MANUAL ? null : Tuner.suggestion(minecraft, s, false);
        if (s.fps() < Settings.goal && next != null) {
            lines.add("Worth a try: " + next.title);
        }
        History.Data history = History.get();
        if (!history.runs.isEmpty()) {
            lines.add("Benchmark: " + history.runs.getLast().text());
        }
        for (History.Change change : history.changes.reversed()) {
            if (lines.size() == 8) {
                break;
            }
            lines.add(change.text());
        }
        return lines;
    }

    private static int rows() {
        int count = tab == Feature.Tab.LOOK ? Theme.values().length : 0;
        for (Feature f : Feature.values()) {
            count += f.tab == tab ? 1 : 0;
        }
        return (count + 1) / 2 + (tab == Feature.Tab.PLACES ? Places.here().size() : 0);
    }

    private int visibleRows() {
        int buttons = tab == Feature.Tab.LOOK || tab == Feature.Tab.CLIENT ? 2 : 1; // rows of them at the bottom
        return Math.max(1, (panelH() - 48 - 16 - buttons * (ROW + 2)) / (ROW + 2));
    }

    private boolean visible(int index) {
        return index >= 0 && index / 2 < visibleRows();
    }

    private static void preset(Set<Feature> on) {
        for (Feature f : Feature.values()) {
            if (f.tab == Feature.Tab.PERFORMANCE && f != Feature.COOL_DOWN) {
                f.set(on.contains(f));
            }
        }
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        int w = panelW();
        int h = panelH();
        int left = (width - w) / 2;
        int top = (height - h) / 2;
        Theme theme = Settings.theme;
        if (minecraft.level == null) {
            g.fill(0, 0, width, height, 0x70000000);
        }
        g.fill(left, top, left + w, top + h, theme.panel());
        g.outline(left, top, w, h, theme.border());
        g.text(font, "Pi Client", left + 8, top + 7, theme.accent(), false);
        String fps = minecraft.getFps() + " FPS";
        g.text(font, fps, left + w - 8 - font.width(fps), top + 7, theme.text(), false);
        String about = "";
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            if (hover) {
                about = b.about();
            }
        }
        if (waitingFor == Wait.FEATURE_KEY) {
            about = "Press the key for " + keyFor.title + ". Backspace for none";
        }
        if (tab == Feature.Tab.PLACES && Places.here().isEmpty()) {
            g.text(font, "No places saved in this world yet", left + 12, top + 74, theme.quietText(), false);
        }
        int hidden = rows() - visibleRows();
        if (about.isEmpty() && tab != Feature.Tab.TUNE) {
            about = (hidden > 0 ? "Scroll for more. " : "") + "Right-click a switch to give it a key";
        }
        g.text(font, about, left + 8, top + h - 13, theme.quietText(), false);
        if (tab == Feature.Tab.TUNE) {
            int y = top + 48;
            for (String line : tuneLines()) {
                g.text(font, font.plainSubstrByWidth(line, w - 16), left + 8, y, theme.text(), false);
                y += 11;
            }
        }
        if (hidden > 0) {
            int track = visibleRows() * (ROW + 2) - 2;
            int bar = track * visibleRows() / rows();
            int barY = top + 48 + (track - bar) * scroll / hidden;
            g.fill(left + w - 6, top + 48, left + w - 3, top + 48 + track, theme.button());
            g.fill(left + w - 6, barY, left + w - 3, barY + bar, theme.accent());
        }
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double dx, double dy) {
        scroll -= (int) Math.signum(dy); // kept in range by buttons()
        return true;
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        List<Button> buttons = buttons();
        Places.Place sure = deleting;
        waitingFor = Wait.NOTHING;
        stopNaming(true);
        for (Button b : buttons) {
            if (!b.has(event.x(), event.y())) {
                continue;
            }
            if (event.button() == InputConstants.MOUSE_BUTTON_LEFT) {
                b.click().run();
                deleting = deleting == sure ? null : deleting; // any other click takes the question back
                return true;
            }
            if (event.button() == InputConstants.MOUSE_BUTTON_RIGHT && b.feature() != null) {
                waitingFor = Wait.FEATURE_KEY;
                keyFor = b.feature();
                return true;
            }
        }
        deleting = null;
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        int key = event.key();
        if (naming != null) {
            if (key == InputConstants.KEY_ESCAPE) {
                stopNaming(false);
            } else if (key == InputConstants.KEY_RETURN || key == InputConstants.KEY_NUMPADENTER) {
                stopNaming(true);
            } else if (key == InputConstants.KEY_BACKSPACE && !name.isEmpty()) {
                name = name.substring(0, name.offsetByCodePoints(name.length(), -1));
            }
            return true;
        }
        if (waitingFor != Wait.NOTHING) {
            if (key != InputConstants.KEY_ESCAPE) {
                setKey(key);
            }
            waitingFor = Wait.NOTHING;
            return true;
        }
        if (key == Settings.menuKey) {
            onClose();
            return true;
        }
        return super.keyPressed(event);
    }

    private Button keyButton(int x, int y, int w, String name, Wait wait, int key, String about) {
        boolean waiting = waitingFor == wait;
        return new Button(x, y, w, ROW, waiting ? "Press a key…" : font.plainSubstrByWidth(name + ": " + keyName(key).replace("Left ", "L").replace("Right ", "R"), w - 2), waiting,
                about + " Now: " + keyName(key) + ". Click to change",
                () -> waitingFor = wait);
    }

    private void setKey(int key) {
        boolean none = key == InputConstants.KEY_BACKSPACE;
        switch (waitingFor) {
            case MENU_KEY -> Settings.menuKey = key;
            case ZOOM_KEY -> Settings.zoomKey = key;
            case EMOTE_KEY -> Settings.emoteKey = key;
            case CALL_KEY -> Settings.callKey = key;
            case MUSIC_KEY -> Settings.musicKey = key;
            case LOOK_KEY -> Settings.lookKey = key;
            case LIMP_KEY -> Settings.limpKey = key;
            case PING_KEY -> Settings.pingKey = key;
            case SHARE_KEY -> Settings.shareKey = key;
            case CLIP_KEY -> Settings.clipKey = key;
            case PLACE_KEY -> Settings.placeKey = none ? 0 : key;
            default -> {
                if (none) {
                    Settings.KEYS.remove(keyFor);
                } else {
                    Settings.KEYS.put(keyFor, key);
                }
            }
        }
    }

    @Override
    public boolean charTyped(CharacterEvent event) {
        if (naming == null) {
            return super.charTyped(event);
        }
        if (event.isAllowedChatCharacter() && name.length() < Places.LONGEST_NAME) {
            name += event.codepointAsString();
        }
        return true;
    }

    @Override
    public void removed() {
        stopNaming(true);
        super.removed();
    }
}
