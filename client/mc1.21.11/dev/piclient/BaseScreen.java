package dev.piclient;

import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;

/** A screen for 1.21.11. */
abstract class BaseScreen extends Screen {
    protected BaseScreen(String title) {
        super(Component.literal(title));
    }

    protected abstract void draw(Canvas g, int mouseX, int mouseY);

    @Override
    public void render(GuiGraphics g, int mouseX, int mouseY, float delta) {
        draw(new Canvas(g), mouseX, mouseY);
    }

    @Override
    public void renderBackground(GuiGraphics g, int mouseX, int mouseY, float delta) {
        if (minecraft.level == null) {
            super.renderBackground(g, mouseX, mouseY, delta);
        }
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
