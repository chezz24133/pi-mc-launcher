package dev.piclient;

import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;
import org.joml.Quaternionf;
import org.joml.Vector3f;

/** The few drawing calls Pi Client needs, under one name for every Minecraft version. */
public record Canvas(GuiGraphics g) {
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
        g.renderOutline(x, y, w, h, color);
    }

    public void text(Font font, String text, int x, int y, int color, boolean shadow) {
        g.drawString(font, text, x, y, color, shadow);
    }

    /** The picture of a player in a call. */
    public void picture(int slot, int x, int y, int w, int h) {
        g.blit(Compat.pictureTexture(slot), x, y, x + w, y + h, 0, 1, 0, 1);
    }

    public void item(ItemStack stack, int x, int y) {
        g.renderItem(stack, x, y);
    }

    /** Players, standing upright: (0, 0) of theirs is in the middle of this place. scale: pixels for a block. */
    public void players(EntityRenderState state, float scale, int x1, int y1, int x2, int y2) {
        g.submitEntityRenderState(state, scale, new Vector3f(), new Quaternionf().rotationZ((float) Math.PI), null, x1, y1, x2, y2);
    }

    public void gradient(int x1, int y1, int x2, int y2, int top, int bottom) {
        g.fillGradient(x1, y1, x2, y2, top, bottom);
    }

    /** Draw at (0, 0) in the given place and size until {@link #pop}. */
    public void push(int x, int y, float scale) {
        g.pose().pushMatrix();
        g.pose().translate(x, y);
        g.pose().scale(scale, scale);
    }

    /** Also turned, by an angle to the right. */
    public void push(float x, float y, float scale, float angle) {
        g.pose().pushMatrix();
        g.pose().translate(x, y);
        g.pose().rotate(angle);
        g.pose().scale(scale, scale);
    }

    public void picture(Identifier texture, int x, int y, int w, int h) {
        g.blit(texture, x, y, x + w, y + h, 0, 1, 0, 1);
    }

    /** A white box with a hole. */
    public void outlined(int x, int y, int w, int h, int thick) {
        g.fill(x, y, x + w, y + thick, -1);
        g.fill(x, y + h - thick, x + w, y + h, -1);
        g.fill(x, y + thick, x + thick, y + h - thick, -1);
        g.fill(x + w - thick, y + thick, x + w, y + h - thick, -1);
    }

    public void pop() {
        g.pose().popMatrix();
    }
}
