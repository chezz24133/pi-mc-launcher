package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.util.ArrayList;
import java.util.EnumSet;
import java.util.List;
import java.util.Set;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;

/** The Pi Client menu: tabs at the top, a switch for each feature below. */
public final class MenuScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final int GAP = 4;
    private static final Set<Feature> BALANCED = EnumSet.of(
            Feature.NO_CLOUDS, Feature.NO_SHADOWS, Feature.NEAR_ENTITIES, Feature.NEAR_BLOCKS, Feature.IDLE_FPS);
    private static Feature.Tab tab = Feature.Tab.HUD;

    private record Button(int x, int y, int w, int h, String label, Feature feature, boolean lit, String about, Runnable click) {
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
        return InputConstants.Type.KEYBOARD.getOrCreate(key).getDisplayName().getString();
    }

    private int panelW() {
        return Math.min(width - 8, 320);
    }

    private int panelH() {
        return Math.min(height - 8, 204);
    }

    private List<Button> buttons() {
        List<Button> list = new ArrayList<>();
        int w = panelW() - 16;
        int x = (width - w) / 2;
        int y = (height - panelH()) / 2 + 22;
        int third = (w - 2 * GAP) / 3;
        int half = (w - GAP) / 2;
        for (Feature.Tab t : Feature.Tab.values()) {
            list.add(new Button(x + t.ordinal() * (third + GAP), y, third, ROW, t.title, null, t == tab, "", () -> {
                tab = t;
                waitingFor = 0;
            }));
        }
        y += ROW + 8;
        int i = 0;
        for (Feature f : Feature.values()) {
            if (f.tab == tab) {
                list.add(new Button(x + i % 2 * (half + GAP), y + i / 2 * (ROW + 2), half, ROW, f.title, f, f.on(), f.about,
                        () -> f.set(!f.on())));
                i++;
            }
        }
        y = (height + panelH()) / 2 - 36;
        switch (tab) {
            case HUD -> {
                list.add(new Button(x, y, half, ROW, "Move HUD…", null, false, "Drag each part where you want it",
                        () -> minecraft.gui.setScreen(new MoveHudScreen())));
                list.add(new Button(x + half + GAP, y, half, ROW, "Reset positions", null, false, "Put every part back",
                        Settings.POSITIONS::clear));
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

    private static void preset(Set<Feature> on) {
        for (Feature f : Feature.values()) {
            if (f.tab == Feature.Tab.PERFORMANCE) {
                f.set(on.contains(f));
            }
        }
    }

    @Override
    protected void draw(GuiGraphicsExtractor g, int mx, int my) {
        int w = panelW();
        int h = panelH();
        int left = (width - w) / 2;
        int top = (height - h) / 2;
        g.fill(left, top, left + w, top + h, 0xE01B1D22);
        g.outline(left, top, w, h, 0xFF3A3D45);
        g.text(font, "Pi Client", left + 8, top + 7, Hud.ACCENT);
        String fps = minecraft.getFps() + " FPS";
        g.text(font, fps, left + w - 8 - font.width(fps), top + 7, Hud.WHITE);
        String about = "";
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            boolean filled = b.lit && b.feature == null;
            g.fill(b.x, b.y, b.x + b.w, b.y + b.h, filled ? 0xFFB3541E : hover ? 0xFF3A3E48 : 0xFF2A2D35);
            int textY = b.y + (b.h - 8) / 2;
            if (b.feature == null) {
                g.text(font, b.label, b.x + (b.w - font.width(b.label)) / 2, textY, Hud.WHITE);
            } else {
                g.text(font, b.label, b.x + 6, textY, Hud.WHITE);
                int sx = b.x + b.w - 26;
                int sy = b.y + (b.h - 10) / 2;
                g.fill(sx, sy, sx + 20, sy + 10, b.lit ? Hud.ACCENT : 0xFF555A66);
                int knob = b.lit ? sx + 11 : sx + 1;
                g.fill(knob, sy + 1, knob + 8, sy + 9, Hud.WHITE);
            }
            if (hover) {
                about = b.about;
            }
        }
        g.text(font, about, left + 8, top + h - 13, 0xFFB8BCC6);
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
