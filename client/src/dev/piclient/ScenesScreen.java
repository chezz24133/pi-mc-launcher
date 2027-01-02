package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import java.io.IOException;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.List;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.input.MouseButtonEvent;

/** What is behind the title screen: the village, a place you captured, or the game's own picture. */
public final class ScenesScreen extends BaseScreen {
    private static final int ROW = 18;
    private static final int WIDE = 210;

    private final Screen back;
    private List<String> saved = Scene.saved();
    private int scroll;
    private String sure; // asked before it is deleted

    public ScenesScreen(Screen back) {
        super("Place");
        this.back = back;
    }

    private int rows() {
        return Math.max(1, (height - 90) / (ROW + 2));
    }

    private static String title(String name) {
        return name.equals(Scene.VILLAGE) ? "Village" : name.equals(Scene.PICTURE) ? "Minecraft's picture" : name.substring(0, name.length() - Scene.ENDING.length());
    }

    private List<String> names() {
        List<String> names = new ArrayList<>(List.of(Scene.VILLAGE));
        names.addAll(saved);
        names.add(Scene.PICTURE);
        return names;
    }

    private Button button(String name, int index) {
        String about = name.equals(Scene.VILLAGE) ? "Made of the game's own houses" : name.equals(Scene.PICTURE) ? "Not in 3D, for slow computers"
                : name.equals(sure) ? "Right click again to delete it and its mini world for good" : "Right click to delete it";
        return new Button(8, 32 + (index - scroll) * (ROW + 2), saved.contains(name) ? WIDE - 44 : WIDE, ROW, name.equals(sure) ? "Delete it?" : title(name), Settings.scene.equals(name), about, () -> Scene.choose(name));
    }

    private Button share(String name, int index) {
        String why = Gifts.problem();
        return new Button(8 + WIDE - 42, 32 + (index - scroll) * (ROW + 2), 42, ROW, "Share", false,
                why.isEmpty() ? "To your party, without the world it is from" : why, () -> Gifts.place(minecraft, name));
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        Theme theme = Settings.theme;
        List<String> names = names();
        scroll = Math.clamp(scroll, 0, Math.max(0, names.size() - rows()));
        g.fill(0, 0, WIDE + 16, height, theme.panel());
        g.text(font, "Behind the title screen", 8, 12, theme.accent(), false);
        Place3d.Home home = Scene.home();
        String about = !Scene.problem().isEmpty() || home == null ? Scene.problem()
                : MiniWorld.is(home.world()) ? "Play here opens a mini world of it" : "Play here opens your world";
        for (int i = scroll; i < Math.min(names.size(), scroll + rows()); i++) {
            Button b = button(names.get(i), i);
            boolean hover = b.has(mx, my);
            b.draw(g, font, hover);
            about = hover ? b.about() : about;
            if (saved.contains(names.get(i))) {
                Button share = share(names.get(i), i);
                hover = share.has(mx, my);
                share.draw(g, font, hover);
                about = hover ? share.about() : about;
            }
        }
        about = Friends.notice().isEmpty() ? about : Friends.notice();
        g.text(font, about, 8, height - 48, theme.quietText(), false);
        g.text(font, "To add one, open the pause menu in a", 8, height - 30, theme.quietText(), false);
        g.text(font, "world and press \"Capture for title\"", 8, height - 19, theme.quietText(), false);
    }

    @Override
    public boolean mouseScrolled(double mx, double my, double dx, double dy) {
        scroll -= (int) Math.signum(dy);
        return true;
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        List<String> names = names();
        for (int i = scroll; i < Math.min(names.size(), scroll + rows()); i++) {
            String name = names.get(i);
            if (saved.contains(name) && share(name, i).has(event.x(), event.y())) {
                share(name, i).click().run();
                return true;
            }
            if (!button(name, i).has(event.x(), event.y())) {
                continue;
            }
            if (event.button() == InputConstants.MOUSE_BUTTON_LEFT) {
                sure = null;
                Scene.choose(name);
            } else if (event.button() == InputConstants.MOUSE_BUTTON_RIGHT && saved.contains(name)) {
                if (name.equals(sure)) {
                    delete(name);
                } else {
                    sure = name;
                }
            }
            return true;
        }
        sure = null;
        return super.mouseClicked(event, doubleClick);
    }

    private void delete(String name) {
        try {
            Files.deleteIfExists(Scene.FOLDER.resolve(name));
            MiniWorld.delete(name);
        } catch (IOException e) {
            Lobby.LOG.warn("Could not delete {}", name, e);
        }
        sure = null;
        saved = Scene.saved();
        if (Settings.scene.equals(name)) {
            Scene.choose(Scene.VILLAGE);
        }
    }

    @Override
    public void onClose() {
        Compat.setScreen(minecraft, back);
    }
}
