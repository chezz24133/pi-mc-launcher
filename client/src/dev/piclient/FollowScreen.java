package dev.piclient;

import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.MouseButtonEvent;

/** The party's leader went somewhere, and you go there too in a moment, unless you'd rather stay. */
final class FollowScreen extends BaseScreen {
    private static final int W = 260;
    private static final int H = 84;
    private static final int SECONDS = 6;

    private final Friends.Goal goal;
    private final Screen back;
    private final boolean waits;
    private final long start = System.nanoTime();

    /** `waits`: it doesn't go by itself, because others are in your world. */
    FollowScreen(Friends.Goal goal, Screen back, boolean waits) {
        super("Party");
        this.goal = goal;
        this.back = back;
        this.waits = waits;
    }

    private int left() {
        return (int) Math.max(0, SECONDS - (System.nanoTime() - start) / 1_000_000_000L);
    }

    @Override
    public void onClose() {
        Compat.setScreen(minecraft, back);
    }

    @Override
    public void tick() {
        super.tick();
        if (!waits && left() == 0) {
            go();
        }
    }

    private void go() {
        onClose();
        Friends.go(minecraft, goal);
    }

    private List<Button> buttons() {
        List<Button> list = new ArrayList<>();
        int x = (width - W) / 2 + 8;
        int y = (height + H) / 2 - 24;
        int w = (W - 20) / 2;
        list.add(new Button(x, y, w, 16, waits ? "Go" : "Go now (" + left() + ")", true, "", this::go));
        list.add(new Button(x + w + 4, y, w, 16, "Stay here", false, "", this::onClose));
        return list;
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        int x = (width - W) / 2;
        int y = (height - H) / 2;
        g.fill(x, y, x + W, y + H, theme.panel());
        g.outline(x, y, W, H, theme.border());
        g.text(font, font.plainSubstrByWidth("Your party goes with " + goal.name, W - 16), x + 8, y + 8, theme.accent(), false);
        g.text(font, font.plainSubstrByWidth(goal.where(), W - 16), x + 8, y + 24, theme.text(), false);
        String about = waits ? "Others are in your world, and have to leave it" : goal.host.isEmpty() ? "That server sees your internet address" : "";
        g.text(font, font.plainSubstrByWidth(about, W - 16), x + 8, y + 40, theme.quietText(), false);
        for (Button b : buttons()) {
            b.draw(g, font, b.has(mx, my));
        }
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        for (Button b : buttons()) {
            if (b.has(event.x(), event.y())) {
                b.click().run();
                return true;
            }
        }
        return super.mouseClicked(event, doubleClick);
    }
}
