package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.MouseButtonEvent;

/** Sends the camera in your world, or what you see, to OBS, or makes it a webcam. */
public final class StreamScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final int GAP = 4;
    private static final int HIGH = 196;

    private final Screen back;

    public StreamScreen(Screen back) {
        super("Stream");
        this.back = back;
    }

    private int panelW() {
        return Math.min(width - 8, 320);
    }

    private int left() {
        return (width - panelW()) / 2 + 8;
    }

    private int top() {
        return Math.max(0, (height - HIGH) / 2);
    }

    private static void save(Runnable change) {
        change.run();
        Settings.save();
    }

    private List<Button> buttons() {
        List<Button> list = new ArrayList<>();
        int x = left();
        int w = panelW() - 16;
        int y = top() + 34;
        int half = (w - GAP) / 2;
        boolean camera = minecraft.player != null && Props.camera(minecraft) != null;
        list.add(new Button(x, y, half, ROW, "Camera", !Settings.streamView,
                camera ? "What the camera in your world films" : "What you see, until you put a camera with N", () -> save(() -> Settings.streamView = false)));
        list.add(new Button(x + half + GAP, y, half, ROW, "My view", Settings.streamView, "What you see, without your chat and menus",
                () -> save(() -> Settings.streamView = true)));
        int each = (w - (Broadcast.SIZES.size() - 1) * GAP) / Broadcast.SIZES.size();
        for (int i = 0; i < Broadcast.SIZES.size(); i++) {
            int index = i;
            Broadcast.Size size = Broadcast.SIZES.get(i);
            list.add(new Button(x + i * (each + GAP), y + 36, each, ROW, size.title(), Settings.streamSize == i,
                    size.w() + " x " + size.h() + ". Bigger pictures take more of your computer", () -> save(() -> Settings.streamSize = index)));
        }
        int quarter = (w - 3 * GAP) / 4;
        for (int i = 0; i < Broadcast.RATES.length; i++) {
            int index = i;
            list.add(new Button(x + i * (quarter + GAP), y + 58, quarter, ROW, Broadcast.RATES[i] + " FPS", Settings.streamRate == i,
                    "Pictures a second. The camera costs you one frame for each", () -> save(() -> Settings.streamRate = index)));
        }
        list.add(new Button(x, y + 82, w - 84, ROW, "For OBS", true, null, 0, Broadcast.obs(),
                "In OBS: add a Browser source with this address", () -> Broadcast.obs(!Broadcast.obs())));
        list.add(new Button(x + w - 80, y + 82, 80, ROW, "Copy address", false, Broadcast.address(), () -> {
            minecraft.keyboardHandler.setClipboard(Broadcast.address());
            PiClient.flash("Copied " + Broadcast.address(), 3);
        }));
        if (Broadcast.webcamPossible()) {
            list.add(new Button(x, y + 116, w, ROW, "As a webcam", true, null, 0, Broadcast.webcam(),
                    "Other apps find it as \"Pi Client Camera\"", () -> Broadcast.webcam(!Broadcast.webcam())));
        }
        return list;
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        if (minecraft.level == null) {
            g.fill(0, 0, width, height, 0x70000000);
        }
        int x = left();
        int y = top() + 34;
        int w = panelW() - 16;
        g.fill(x - 8, top(), x - 8 + panelW(), top() + HIGH, theme.panel());
        g.outline(x - 8, top(), panelW(), HIGH, theme.border());
        g.text(font, "Stream", x, top() + 7, theme.accent(), false);
        g.text(font, "Shows", x, y - 11, theme.quietText(), false);
        g.text(font, "Size", x, y + 25, theme.quietText(), false);
        String about = "Off again when the game closes. Only this computer can watch";
        for (Button b : buttons()) {
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            about = hover ? b.about() : about;
        }
        String obs = Broadcast.obs() ? Broadcast.address() + "  " + Broadcast.obsStatus() : Broadcast.obsStatus();
        g.text(font, font.plainSubstrByWidth(obs, w), x, y + 103, theme.text(), false);
        g.text(font, font.plainSubstrByWidth(Broadcast.webcamStatus(), w), x, y + 137, theme.text(), false);
        g.text(font, font.plainSubstrByWidth(about, w), x, top() + HIGH - 12, theme.quietText(), false);
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        if (event.button() == InputConstants.MOUSE_BUTTON_LEFT) {
            for (Button b : buttons()) {
                if (b.has(event.x(), event.y())) {
                    b.click().run();
                    return true;
                }
            }
        }
        return super.mouseClicked(event, doubleClick);
    }

    @Override
    public void onClose() {
        Compat.setScreen(minecraft, back);
    }
}
