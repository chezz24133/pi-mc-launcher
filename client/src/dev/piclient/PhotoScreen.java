package dev.piclient;

import java.awt.image.BufferedImage;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.Screenshot;
import net.minecraft.client.input.KeyEvent;
import net.minecraft.client.input.MouseButtonEvent;

/** A picture of you and your party in the place behind the title screen, without any buttons in it. */
public final class PhotoScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final double MOST_TURN = 75; // degrees
    private static final int TIMER = 3; // seconds

    private double turn;
    private double zoom = 1.15;
    private double lift;
    private boolean still;
    private long due; // when the picture is taken, or 0
    private int clean; // frames without buttons
    private BufferedImage last;
    private boolean flash;
    private String said = "Drag to move the camera, scroll to get closer. Keys 1 to 9 are your emotes";

    public PhotoScreen() {
        super("Photo");
    }

    private List<Button> buttons() {
        List<Button> list = new ArrayList<>();
        int y = height - 26;
        int w = Math.min(84, (width - 24) / 5);
        int x = (width - 5 * w - 16) / 2;
        list.add(new Button(x, y, w, ROW, "Take it", true, "Saves it with your screenshots, as big as this window", () -> take(0)));
        list.add(new Button(x + w + 4, y, w, ROW, "In " + TIMER + " s", false, "Time to start an emote", () -> take(TIMER)));
        list.add(new Button(x + 2 * (w + 4), y, w, ROW, still ? "Go on" : "Freeze", still, "Everyone stays the way they are right now", () -> still = !still));
        list.add(new Button(x + 3 * (w + 4), y, w, ROW, "Share", false, last == null ? "Take one first" : Gifts.problem().isEmpty() ? "Shows the last one to your party" : Gifts.problem(), () -> {
            if (last != null) {
                Gifts.picture(minecraft, last);
                said = "";
            }
        }));
        list.add(new Button(x + 4 * (w + 4), y, w, ROW, "Back", false, "", this::onClose));
        return list;
    }

    private void take(int seconds) {
        due = Math.max(1, System.nanoTime() + seconds * 1_000_000_000L);
        clean = 0;
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Lobby.photo(g, turn, zoom, lift, still);
        long left = due == 0 ? 0 : due - System.nanoTime();
        if (due != 0 && left <= 0) {
            clean++;
            return;
        }
        Theme theme = Settings.theme;
        if (due != 0) {
            g.push(width / 2 - 6, 20, 3);
            g.text(font, String.valueOf(left / 1_000_000_000L + 1), 0, 0, 0xFFFFFFFF, true);
            g.pop();
            return;
        }
        String about = !Friends.notice().isEmpty() ? Friends.notice() : said;
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            about = hover && !b.about().isEmpty() ? b.about() : about;
        }
        int w = font.width(about);
        g.fill((width - w) / 2 - 6, height - 44, (width + w) / 2 + 6, height - 30, about.isEmpty() ? 0 : 0x90000000);
        g.text(font, about, (width - w) / 2, height - 41, theme.text(), false);
    }

    /** Between two frames: what is there is the whole last one. */
    @Override
    public void tick() {
        super.tick();
        if (due == 0 || clean < 3 || flash) {
            return;
        }
        flash = true;
        Screenshot.takeScreenshot(Compat.mainTarget(minecraft), image -> {
            int w = image.getWidth();
            int h = image.getHeight();
            BufferedImage picture = new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB);
            try (image) {
                picture.setRGB(0, 0, w, h, image.getPixels(), 0, w);
            }
            last = picture;
            due = 0;
            flash = false;
            Gifts.save(minecraft, picture, "title-screen", line -> said = line);
        });
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        for (Button b : due == 0 ? buttons() : List.<Button>of()) {
            if (b.has(event.x(), event.y())) {
                b.click().run();
                return true;
            }
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public boolean mouseDragged(MouseButtonEvent event, double dx, double dy) {
        turn = Math.clamp(turn + dx * 0.4, -MOST_TURN, MOST_TURN);
        lift = Math.clamp(lift + dy / height * 2, -0.8, 0.8);
        return true;
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double dx, double dy) {
        zoom = Math.clamp(zoom * (dy > 0 ? 1.1 : 1 / 1.1), 0.6, 2.6);
        return true;
    }

    @Override
    public boolean keyPressed(KeyEvent event) {
        return Lobby.number(minecraft, event.key()) || super.keyPressed(event);
    }

    @Override
    public void onClose() {
        Compat.setScreen(minecraft, null); // the title screen, as long as there is no world
    }

    @Override
    public void removed() {
        Scene.orbit = 0;
        Scene.still = false;
        super.removed();
    }
}
