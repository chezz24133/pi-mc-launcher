package dev.piclient;

import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

/**
 * A screen that works on every supported Minecraft version. 26.4 dropped the mouse and time arguments from the
 * drawing methods, so both forms are here and neither can carry @Override.
 */
abstract class BaseScreen extends Screen {
    protected BaseScreen(String title) {
        super(Component.literal(title));
    }

    protected abstract void draw(GuiGraphicsExtractor g, int mouseX, int mouseY);

    public void extractRenderState(GuiGraphicsExtractor g, int mouseX, int mouseY, float delta) {
        draw(g, mouseX, mouseY);
    }

    public void extractRenderState(GuiGraphicsExtractor g) {
        draw(g, (int) minecraft.mouseHandler.getScaledXPos(minecraft.getWindow()),
                (int) minecraft.mouseHandler.getScaledYPos(minecraft.getWindow()));
    }

    public void extractBackground(GuiGraphicsExtractor g, int mouseX, int mouseY, float delta) {}

    public void extractBackground(GuiGraphicsExtractor g) {}

    @Override
    public boolean isPauseScreen() {
        return false; // so you can see what a switch does to the frame rate
    }

    @Override
    public void removed() {
        Settings.save();
    }
}
