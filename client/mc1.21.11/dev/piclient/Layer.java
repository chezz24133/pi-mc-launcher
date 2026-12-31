package dev.piclient;

import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.components.Renderable;

/** Something to draw on a screen of the game. */
abstract class Layer implements Renderable {
    protected abstract void draw(Canvas g, int mouseX, int mouseY);

    @Override
    public void render(GuiGraphics g, int mouseX, int mouseY, float delta) {
        draw(new Canvas(g), mouseX, mouseY);
    }
}
