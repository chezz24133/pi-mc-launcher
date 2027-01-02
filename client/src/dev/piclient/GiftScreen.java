package dev.piclient;

import java.awt.image.BufferedImage;
import java.util.List;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.MouseButtonEvent;

/** A picture that someone of your party shared. */
final class GiftScreen extends BaseScreen {
    private static final int SLOT = 10; // its texture, see build_client.py
    private static final int W = 960;
    private static final int H = 540;

    private final Screen back;
    private final Gifts.Gift gift;
    private final BufferedImage image;
    private boolean shown;
    private String said = "";

    GiftScreen(Screen back, Gifts.Gift gift, BufferedImage image) {
        super("Picture");
        this.back = back;
        this.gift = gift;
        this.image = image;
    }

    private List<Button> buttons() {
        int x = width / 2;
        return List.of(new Button(x - 82, height - 24, 80, 18, "Save", false, "", () -> Gifts.save(minecraft, image, gift.owner(), line -> said = line)),
                new Button(x + 2, height - 24, 80, 18, "Back", true, "", this::onClose));
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        if (!shown) {
            shown = true;
            Lobby.LOG.info("Friends: a picture of {} by {}", image.getWidth() + "x" + image.getHeight(), gift.owner());
            Compat.upload(SLOT, Gifts.fit(image, W, H).getRGB(0, 0, W, H, null, 0, W), W, H);
        }
        g.fill(0, 0, width, height, 0xC0000000);
        String title = said.isEmpty() ? "From " + gift.owner() : said;
        g.text(font, title, (width - font.width(title)) / 2, 8, 0xFFFFFFFF, true);
        double part = Math.min((width - 16) / (double) image.getWidth(), (height - 52) / (double) image.getHeight());
        int w = (int) (image.getWidth() * part);
        int h = (int) (image.getHeight() * part);
        g.picture(SLOT, (width - w) / 2, 22 + (height - 52 - h) / 2, w, h);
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

    @Override
    public void onClose() {
        Compat.setScreen(minecraft, back);
    }
}
