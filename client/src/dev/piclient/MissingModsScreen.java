package dev.piclient;

import java.io.IOException;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.MouseButtonEvent;
import org.slf4j.LoggerFactory;

/** Between you and a world or server with mods that you don't have. The launcher can get them, and brings you back here. */
final class MissingModsScreen extends BaseScreen {
    private static final int W = 300;
    private static final int LINES = 8;
    private static final int H = 74 + LINES * 11;

    private final String title;
    private final List<String> names;
    private final String tryAbout;
    private final Runnable tryAnyway;
    private final Screen back;
    private final List<String> order;
    private long leaving;

    /** `order`: what the launcher does with it. `tryAnyway` and `back` can be null. */
    MissingModsScreen(String title, List<String> names, String tryAbout, Runnable tryAnyway, Screen back, List<String> order) {
        super("Missing mods");
        this.title = title;
        this.names = names;
        this.tryAbout = tryAbout;
        this.tryAnyway = tryAnyway;
        this.back = back;
        this.order = order;
    }

    @Override
    public void onClose() {
        Compat.setScreen(minecraft, back);
    }

    private static List<String> command() {
        List<String> parts = new ArrayList<>();
        int count = Integer.getInteger("piclient.player", 0);
        for (int i = 0; i < count - 1; i++) { // the last one says what to do
            parts.add(System.getProperty("piclient.player." + i, ""));
        }
        return parts;
    }

    private List<Button> buttons() {
        List<Button> list = new ArrayList<>();
        int x = (width - W) / 2 + 8;
        int y = (height + H) / 2 - 24;
        int w = (W - 16 - 8) / 3;
        if (!command().isEmpty()) {
            list.add(new Button(x, y, w, 16, leaving != 0 ? "Restarting…" : "Get mods", true, "The launcher restarts the game with them", this::get));
        }
        if (tryAnyway != null) {
            list.add(new Button(x + w + 4, y, w, 16, "Try anyway", false, tryAbout, tryAnyway));
        }
        list.add(new Button(x + 2 * (w + 4), y, w, 16, "Back", false, "", this::onClose));
        return list;
    }

    private void get() {
        if (leaving != 0) {
            return;
        }
        List<String> parts = command();
        parts.addAll(order);
        try {
            new ProcessBuilder(parts).redirectOutput(ProcessBuilder.Redirect.DISCARD).redirectError(ProcessBuilder.Redirect.DISCARD).start();
            leaving = System.nanoTime();
        } catch (IOException e) {
            LoggerFactory.getLogger("Pi Client").warn("Could not start the launcher", e);
            Friends.notice("The launcher could not be started");
        }
    }

    @Override
    public void tick() {
        super.tick();
        if (leaving != 0 && System.nanoTime() - leaving > 1_500_000_000L) {
            minecraft.stop(); // saves an open world, like closing the window
        }
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        int x = (width - W) / 2;
        int y = (height - H) / 2;
        g.fill(x, y, x + W, y + H, theme.panel());
        g.outline(x, y, W, H, theme.border());
        g.text(font, font.plainSubstrByWidth(title, W - 16), x + 8, y + 8, theme.accent(), false);
        for (int i = 0; i < Math.min(LINES, names.size()); i++) {
            String line = i == LINES - 1 && names.size() > LINES ? "and " + (names.size() - i) + " more" : names.get(i);
            g.text(font, font.plainSubstrByWidth(line, W - 24), x + 14, y + 24 + i * 11, theme.text(), false);
        }
        String about = "Only join people you trust: mods are programs.";
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            about = hover && !b.about().isEmpty() ? b.about() : about;
        }
        g.text(font, font.plainSubstrByWidth(about, W - 16), x + 8, y + H - 38, theme.quietText(), false);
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
