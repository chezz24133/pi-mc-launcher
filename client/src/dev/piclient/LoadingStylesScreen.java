package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.MouseButtonEvent;

/** The animations of the loading screen. The one under the mouse plays, or else the chosen one. */
public final class LoadingStylesScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final int WIDE = 120;

    private final Screen back;
    private int scroll;
    private LoadingArt.Style shown = Loading.style();
    private long began = System.nanoTime();

    public LoadingStylesScreen(Screen back) {
        super("Loading screen");
        this.back = back;
    }

    private int rows() {
        return Math.max(1, (height - 60) / (ROW + 2));
    }

    private Button button(LoadingArt.Style style) {
        return new Button(8, 32 + (style.ordinal() - scroll) * (ROW + 2), WIDE, ROW, style.title, Loading.style() == style, style.about, () -> Loading.choose(style));
    }

    /** The one at this place, or null. */
    private LoadingArt.Style at(double mx, double my) {
        for (LoadingArt.Style style : LoadingArt.Style.values()) {
            if (style.ordinal() >= scroll && style.ordinal() < scroll + rows() && button(style).has(mx, my)) {
                return style;
            }
        }
        return null;
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        int count = LoadingArt.Style.values().length;
        scroll = Math.clamp(scroll, 0, Math.max(0, count - rows()));
        g.fill(0, 0, width, height, theme.panel());
        g.text(font, "Loading screen", 8, 12, theme.accent(), false);
        LoadingArt.Style hover = at(mx, my);
        for (LoadingArt.Style style : LoadingArt.Style.values()) {
            if (style.ordinal() >= scroll && style.ordinal() < scroll + rows()) {
                button(style).draw(g, font, style == hover);
            }
        }
        LoadingArt.Style wanted = hover == null ? Loading.style() : hover;
        if (wanted != shown) {
            shown = wanted;
            began = System.nanoTime();
        }
        int left = WIDE + 20;
        int w = Math.min(width - left - 8, (height - 76) * 16 / 9);
        int h = w * 9 / 16;
        g.outline(left - 1, 31, w + 2, h + 2, theme.border());
        Loading.preview(g, left, 32, w, h, shown, (System.nanoTime() - began) / 1e9);
        g.text(font, shown.title + (shown == Loading.style() ? " (chosen)" : ""), left, 32 + h + 7, theme.text(), false);
        g.text(font, font.plainSubstrByWidth(shown.about, width - left - 8), left, 32 + h + 18, theme.quietText(), false);
        g.text(font, count > rows() ? "Scroll for more. The launcher shows it too" : "The launcher shows it too", 8, height - 16, theme.quietText(), false);
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double dx, double dy) {
        scroll -= (int) Math.signum(dy);
        return true;
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        LoadingArt.Style style = at(event.x(), event.y());
        if (style != null && event.button() == InputConstants.MOUSE_BUTTON_LEFT) {
            Loading.choose(style);
            return true;
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public void onClose() {
        Compat.setScreen(minecraft, back);
    }
}
