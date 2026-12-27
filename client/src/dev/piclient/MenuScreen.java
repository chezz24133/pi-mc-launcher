package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;
import java.util.Set;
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

    private record Button(int x, int y, int w, int h, String label, Feature feature, Theme theme, boolean lit, String about, Runnable click) {
        Button(int x, int y, int w, int h, String label, Feature feature, boolean lit, String about, Runnable click) {
            this(x, y, w, h, label, feature, null, lit, about, click);
        }

        boolean has(double mx, double my) {
            return mx >= x && mx < x + w && my >= y && my < y + h;
        }
    }

    private int waitingFor; // 1: menu key, 2: zoom key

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
        int tabW = (w - (Feature.Tab.values().length - 1) * GAP) / Feature.Tab.values().length;
        int half = (w - GAP) / 2;
        for (Feature.Tab t : Feature.Tab.values()) {
            list.add(new Button(x + t.ordinal() * (tabW + GAP), y, tabW, ROW, t.title, null, t == tab, "", () -> {
                tab = t;
                scroll = 0;
                waitingFor = 0;
            }));
        }
        y += ROW + 8;
        scroll = Math.clamp(scroll, 0, Math.max(0, rows() - visibleRows()));
        int i = -2 * scroll;
        if (tab == Feature.Tab.LOOK) {
            for (Theme t : Theme.values()) {
                if (visible(i)) {
                    list.add(new Button(x + i % 2 * (half + GAP), y + i / 2 * (ROW + 2), half, ROW, t.title, null, t,
                            t == Settings.theme, "The colors of the menu and the HUD", () -> Settings.theme = t));
                }
                i++;
            }
        }
        for (Feature f : Feature.values()) {
            if (f.tab == tab) {
                if (visible(i)) {
                    list.add(new Button(x + i % 2 * (half + GAP), y + i / 2 * (ROW + 2), half, ROW, f.title, f, f.on(), f.about,
                            () -> f.set(!f.on())));
                }
                i++;
            }
        }
        y = (height + panelH()) / 2 - 36;
        switch (tab) {
            case HUD -> {
                list.add(new Button(x, y, third, ROW, "Move HUD…", null, false, "Drag each part where you want it",
                        () -> Compat.setScreen(minecraft, new MoveHudScreen())));
                list.add(new Button(x + third + GAP, y, third, ROW, "Size: " + Settings.hudSize + "%", null, false,
                        "How big the HUD is", () -> Settings.hudSize = nextSize()));
                list.add(new Button(x + 2 * (third + GAP), y, third, ROW, "Reset places", null, false, "Put every part back",
                        Settings.POSITIONS::clear));
            }
            case LOOK -> {
                list.add(new Button(x, y, third, ROW, "Glow: " + Bloom.STRENGTHS[Settings.bloomStrength], null, false,
                        "How strong the bloom is",
                        () -> Settings.bloomStrength = (Settings.bloomStrength + 1) % Bloom.STRENGTHS.length));
                list.add(new Button(x + third + GAP, y, third, ROW, "Size: " + Bloom.SPREADS[Settings.bloomSpread], null, false,
                        "How far the bloom reaches",
                        () -> Settings.bloomSpread = (Settings.bloomSpread + 1) % Bloom.SPREADS.length));
                list.add(new Button(x + 2 * (third + GAP), y, third, ROW, "Glows: " + Bloom.STARTS[Settings.bloomStart], null, false,
                        "How bright something has to be to glow",
                        () -> Settings.bloomStart = (Settings.bloomStart + 1) % Bloom.STARTS.length));
            }
            case CLIENT -> {
                list.add(new Button(x, y, half, ROW, waitingFor == 1 ? "Press a key…" : "Menu key: " + keyName(Settings.menuKey),
                        null, waitingFor == 1, "Click, then press the new key", () -> waitingFor = 1));
                list.add(new Button(x + half + GAP, y, half, ROW,
                        waitingFor == 2 ? "Press a key…" : "Zoom key: " + keyName(Settings.zoomKey),
                        null, waitingFor == 2, "Click, then press the new key", () -> waitingFor = 2));
            }
            case PERFORMANCE -> {
                list.add(new Button(x, y, third, ROW, "Best looks", null, false, "Everything is drawn", () -> preset(EnumSet.of(Feature.IDLE_FPS))));
                list.add(new Button(x + third + GAP, y, third, ROW, "Balanced", null, false, "Skips what you'll hardly miss", () -> preset(BALANCED)));
                list.add(new Button(x + 2 * (third + GAP), y, third, ROW, "Most FPS", null, false, "Skips everything it can",
                        () -> preset(EnumSet.allOf(Feature.class))));
            }
        }
        return list;
    }

    private static int nextSize() {
        for (int size : Settings.HUD_SIZES) {
            if (size > Settings.hudSize) {
                return size;
            }
        }
        return Settings.HUD_SIZES[0];
    }

    private static int rows() {
        int count = tab == Feature.Tab.LOOK ? Theme.values().length : 0;
        for (Feature f : Feature.values()) {
            count += f.tab == tab ? 1 : 0;
        }
        return (count + 1) / 2;
    }

    private int visibleRows() {
        return Math.max(1, (panelH() - 48 - 36) / (ROW + 2));
    }

    private boolean visible(int index) {
        return index >= 0 && index / 2 < visibleRows();
    }

    private static void preset(Set<Feature> on) {
        for (Feature f : Feature.values()) {
            if (f.tab == Feature.Tab.PERFORMANCE) {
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
        g.fill(left, top, left + w, top + h, theme.panel());
        g.outline(left, top, w, h, theme.border());
        g.text(font, "Pi Client", left + 8, top + 7, theme.accent(), false);
        String fps = minecraft.getFps() + " FPS";
        g.text(font, fps, left + w - 8 - font.width(fps), top + 7, theme.text(), false);
        String about = "";
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            boolean filled = b.lit && b.feature == null;
            g.fill(b.x, b.y, b.x + b.w, b.y + b.h, filled ? theme.selected() : hover ? theme.hover() : theme.button());
            int textY = b.y + (b.h - 8) / 2;
            if (b.feature == null) {
                g.text(font, b.label, b.x + (b.w - font.width(b.label)) / 2, textY, theme.text(), false);
            } else {
                g.text(font, b.label, b.x + 6, textY, theme.text(), false);
                int sx = b.x + b.w - 26;
                int sy = b.y + (b.h - 10) / 2;
                g.fill(sx, sy, sx + 20, sy + 10, b.lit ? theme.accent() : theme.switchOff());
                int knob = b.lit ? sx + 11 : sx + 1;
                g.fill(knob, sy + 1, knob + 8, sy + 9, 0xFFFFFFFF);
            }
            if (b.theme != null) {
                g.fill(b.x + 5, b.y + 4, b.x + 15, b.y + 14, b.theme.accent());
            }
            if (hover) {
                about = b.about;
            }
        }
        g.text(font, about, left + 8, top + h - 13, theme.quietText(), false);
        int hidden = rows() - visibleRows();
        if (hidden > 0) {
            int track = visibleRows() * (ROW + 2) - 2;
            int bar = track * visibleRows() / rows();
            int barY = top + 48 + (track - bar) * scroll / hidden;
            g.fill(left + w - 6, top + 48, left + w - 3, top + 48 + track, theme.button());
            g.fill(left + w - 6, barY, left + w - 3, barY + bar, theme.accent());
            if (about.isEmpty()) {
                g.text(font, "Scroll for more", left + 8, top + h - 13, theme.quietText(), false);
            }
        }
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double dx, double dy) {
        scroll -= (int) Math.signum(dy); // kept in range by buttons()
        return true;
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        if (event.button() == InputConstants.MOUSE_BUTTON_LEFT) {
            for (Button b : buttons()) {
                if (b.has(event.x(), event.y())) {
                    b.click.run();
                    return true;
                }
            }
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        int key = event.key();
        if (waitingFor != 0) {
            if (key != InputConstants.KEY_ESCAPE) {
                if (waitingFor == 1) {
                    Settings.menuKey = key;
                } else {
                    Settings.zoomKey = key;
                }
            }
            waitingFor = 0;
            return true;
        }
        if (key == Settings.menuKey) {
            onClose();
            return true;
        }
        return super.keyPressed(event);
    }
}
