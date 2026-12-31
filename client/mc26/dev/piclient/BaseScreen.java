package dev.piclient;

import java.lang.reflect.Method;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

/**
 * A screen for 26.3 and 26.4. 26.4 dropped the mouse and time arguments from the
 * drawing methods, so both forms are here and neither can carry @Override.
 */
abstract class BaseScreen extends Screen {
    protected BaseScreen(String title) {
        super(Component.literal(title));
    }

    protected abstract void draw(Canvas g, int mouseX, int mouseY);

    public void extractRenderState(GuiGraphicsExtractor g, int mouseX, int mouseY, float delta) {
        draw(new Canvas(g), mouseX, mouseY);
    }

    public void extractRenderState(GuiGraphicsExtractor g) {
        draw(new Canvas(g), (int) minecraft.mouseHandler.getScaledXPos(minecraft.getWindow()),
                (int) minecraft.mouseHandler.getScaledYPos(minecraft.getWindow()));
    }

    public void extractBackground(GuiGraphicsExtractor g, int mouseX, int mouseY, float delta) {
        panorama(g);
    }

    public void extractBackground(GuiGraphicsExtractor g) {
        panorama(g);
    }

    /** What is behind the title screen. 26.4 dropped the time here too, so it has to be looked up. */
    private void panorama(GuiGraphicsExtractor g) {
        if (minecraft.level != null) {
            return;
        }
        try {
            for (Method method : Screen.class.getDeclaredMethods()) {
                if (method.getName().equals("extractPanorama")) {
                    method.setAccessible(true);
                    method.invoke(this, method.getParameterCount() == 1 ? new Object[] {g} : new Object[] {g, 0f});
                    return;
                }
            }
        } catch (ReflectiveOperationException | RuntimeException e) {
            // then without it
        }
        g.fill(0, 0, width, height, 0xFF000000 | Settings.theme.button());
    }

    @Override
    public boolean isPauseScreen() {
        return false; // so you can see what a switch does to the frame rate
    }

    @Override
    public void removed() {
        Settings.save();
    }
}
