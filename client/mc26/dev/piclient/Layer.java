package dev.piclient;

import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.components.Renderable;

/** Something to draw on a screen of the game. Has the forms of 26.3 and 26.4, see BaseScreen. */
abstract class Layer implements Renderable {
    protected abstract void draw(Canvas g, int mouseX, int mouseY);

    public void extractRenderState(GuiGraphicsExtractor g, int mouseX, int mouseY, float delta) {
        draw(new Canvas(g), mouseX, mouseY);
    }

    public void extractRenderState(GuiGraphicsExtractor g) {
        Minecraft mc = Minecraft.getInstance();
        draw(new Canvas(g), (int) mc.mouseHandler.getScaledXPos(mc.getWindow()), (int) mc.mouseHandler.getScaledYPos(mc.getWindow()));
    }
}
