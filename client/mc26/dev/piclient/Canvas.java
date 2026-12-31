package dev.piclient;

import java.lang.invoke.MethodHandle;
import java.lang.invoke.MethodHandles;
import java.lang.invoke.MethodType;
import java.lang.reflect.Method;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.resources.Identifier;
import net.minecraft.world.item.ItemStack;
import org.joml.Matrix3x2f;
import org.joml.Quaternionf;
import org.joml.Vector3f;

/** The few drawing calls Pi Client needs, under one name for every Minecraft version. */
public record Canvas(GuiGraphicsExtractor g, double seen) implements Loading.Paper {
    public Canvas(GuiGraphicsExtractor g) {
        this(g, 1);
    }

    /** How a picture is drawn, in a color. Its kind has another name in 26.4 than in 26.3. */
    private static final Object PIPELINE;
    private static final MethodHandle TINTED;

    static {
        try {
            Method tinted = null;
            for (Method method : GuiGraphicsExtractor.class.getMethods()) {
                if (method.getName().equals("blit") && method.getParameterCount() == 13) {
                    tinted = method;
                }
            }
            if (tinted == null) {
                throw new NoSuchMethodException("blit");
            }
            Class<?> kind = tinted.getParameterTypes()[0];
            PIPELINE = kind.getSimpleName().equals("GuiPipeline") ? kind.getField("TEXTURED").get(null)
                    : Class.forName("net.minecraft.client.renderer.RenderPipelines").getField("GUI_TEXTURED").get(null);
            TINTED = MethodHandles.lookup().unreflect(tinted).asType(MethodType.methodType(void.class, GuiGraphicsExtractor.class, Object.class, Identifier.class,
                    int.class, int.class, float.class, float.class, int.class, int.class, int.class, int.class, int.class, int.class, int.class));
        } catch (ReflectiveOperationException e) {
            throw new ExceptionInInitializerError(e);
        }
    }

    /** The same, but everything except for pictures is partly gone. */
    Canvas fading(double seen) {
        return new Canvas(g, seen);
    }

    private int color(int color) {
        return seen >= 1 ? color : (int) ((color >>> 24) * seen) << 24 | color & 0xFFFFFF;
    }

    public int width() {
        return g.guiWidth();
    }

    public int height() {
        return g.guiHeight();
    }

    public void fill(int x1, int y1, int x2, int y2, int color) {
        g.fill(x1, y1, x2, y2, color(color));
    }

    public void outline(int x, int y, int w, int h, int color) {
        g.outline(x, y, w, h, color(color));
    }

    public void text(Font font, String text, int x, int y, int color, boolean shadow) {
        if (seen > 0.05) { // nearly nothing would count as all of it
            g.text(font, text, x, y, color(color), shadow);
        }
    }

    /** The picture of a player in a call. */
    public void picture(int slot, int x, int y, int w, int h) {
        g.blit(Compat.pictureTexture(slot), x, y, x + w, y + h, 0, 1, 0, 1);
    }

    public void item(ItemStack stack, int x, int y) {
        g.item(stack, x, y);
    }

    /** Players, standing upright: (0, 0) of theirs is in the middle of this place. scale: pixels for a block. */
    public void players(EntityRenderState state, float scale, int x1, int y1, int x2, int y2) {
        g.entity(state, scale, new Vector3f(), new Quaternionf().rotationZ((float) Math.PI), null, x1, y1, x2, y2);
    }

    public void gradient(int x1, int y1, int x2, int y2, int top, int bottom) {
        g.fillGradient(x1, y1, x2, y2, color(top), color(bottom));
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

    /** (0, 0) to (1, 1) of the game's are stretched to where it goes. */
    public void quad(int u, int v, int w, int h, double x, double y, double ux, double uy, double vx, double vy, int color) {
        g.pose().pushMatrix();
        g.pose().mul(new Matrix3x2f((float) ux, (float) uy, (float) vx, (float) vy, (float) x, (float) y));
        if (u == LoadingArt.WHITE_U && v == LoadingArt.WHITE_V) {
            g.fill(0, 0, 1, 1, color);
        } else {
            tinted(u, v, w, h, color);
        }
        g.pose().popMatrix();
    }

    private void tinted(int u, int v, int w, int h, int color) {
        try {
            TINTED.invokeExact(g, PIPELINE, Loading.PARTS, 0, 0, (float) u, (float) v, 1, 1, w, h, LoadingArt.WIDE, LoadingArt.HIGH, color);
        } catch (Throwable e) {
            throw new IllegalStateException(e);
        }
    }

    public void clip(int x1, int y1, int x2, int y2) {
        g.enableScissor(x1, y1, x2, y2);
    }

    public void unclip() {
        g.disableScissor();
    }

    public void pop() {
        g.pose().popMatrix();
    }
}
