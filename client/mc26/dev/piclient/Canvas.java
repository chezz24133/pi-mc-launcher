package dev.piclient;

import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.world.item.ItemStack;

/** The few drawing calls Pi Client needs, under one name for every Minecraft version. */
public record Canvas(GuiGraphicsExtractor g) {
    public int width() {
        return g.guiWidth();
    }

    public int height() {
        return g.guiHeight();
    }

    public void fill(int x1, int y1, int x2, int y2, int color) {
        g.fill(x1, y1, x2, y2, color);
    }

    public void outline(int x, int y, int w, int h, int color) {
        g.outline(x, y, w, h, color);
    }

    public void text(Font font, String text, int x, int y, int color, boolean shadow) {
        g.text(font, text, x, y, color, shadow);
    }

    /** The picture of a player in a call. */
    public void picture(int slot, int x, int y, int w, int h) {
        g.blit(Compat.pictureTexture(slot), x, y, x + w, y + h, 0, 1, 0, 1);
    }

    public void item(ItemStack stack, int x, int y) {
        g.item(stack, x, y);
    }

    /** Draw at (0, 0) in the given place and size until {@link #pop}. */
    public void push(int x, int y, float scale) {
        g.pose().pushMatrix();
        g.pose().translate(x, y);
        g.pose().scale(scale, scale);
    }

    public void pop() {
        g.pose().popMatrix();
    }
}
