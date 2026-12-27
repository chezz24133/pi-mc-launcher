package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.input.MouseButtonEvent;

/** Drag the HUD parts around. */
final class MoveHudScreen extends BaseScreen {
    private Feature held;
    private double grabX;
    private double grabY;

    MoveHudScreen() {
        super("Move HUD");
    }

    private Feature at(double x, double y) {
        for (Feature f : Feature.values()) {
            if (f.tab == Feature.Tab.HUD && f.on()) {
                int[] b = Hud.box(f, width, height, minecraft, true);
                if (b != null && x >= b[0] && x < b[0] + b[2] && y >= b[1] && y < b[1] + b[3]) {
                    return f;
                }
            }
        }
        return null;
    }

    @Override
    protected void draw(GuiGraphicsExtractor g, int mx, int my) {
        g.fill(0, 0, width, height, 0x60000000);
        String help = "Drag the parts of the HUD. Press Esc when you are done.";
        g.text(font, help, (width - font.width(help)) / 2, height / 2 - 4, Hud.WHITE);
        Hud.drawAll(g, minecraft, true);
        Feature lit = held != null ? held : at(mx, my);
        if (lit != null) {
            int[] b = Hud.box(lit, width, height, minecraft, true);
            g.outline(b[0] - 1, b[1] - 1, b[2] + 2, b[3] + 2, Hud.ACCENT);
        }
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        held = event.button() == InputConstants.MOUSE_BUTTON_LEFT ? at(event.x(), event.y()) : null;
        if (held == null) {
            return super.mouseClicked(event, doubleClick);
        }
        int[] b = Hud.box(held, width, height, minecraft, true);
        grabX = event.x() - b[0];
        grabY = event.y() - b[1];
        return true;
    }

    @Override
    public boolean mouseDragged(MouseButtonEvent event, double dx, double dy) {
        if (held == null) {
            return super.mouseDragged(event, dx, dy);
        }
        int[] b = Hud.box(held, width, height, minecraft, true);
        Settings.POSITIONS.put(held, new float[] {share(event.x() - grabX, width - b[2]), share(event.y() - grabY, height - b[3])});
        return true;
    }

    private static float share(double at, int free) {
        return free <= 0 ? 0f : (float) Math.clamp(at / free, 0.0, 1.0);
    }

    @Override
    public boolean mouseReleased(MouseButtonEvent event) {
        held = null;
        return super.mouseReleased(event);
    }

    @Override
    public void onClose() {
        minecraft.gui.setScreen(new MenuScreen());
    }
}
