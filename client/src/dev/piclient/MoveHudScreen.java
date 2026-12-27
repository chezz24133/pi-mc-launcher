package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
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
                int[] b = Hud.box(f, Hud.scaled(width), Hud.scaled(height), minecraft, true);
                if (b != null && x >= b[0] && x < b[0] + b[2] && y >= b[1] && y < b[1] + b[3]) {
                    return f;
                }
            }
        }
        return null;
    }

    @Override
    protected void draw(Canvas g, int mx, int my) {
        g.fill(0, 0, width, height, 0x60000000);
        String help = "Drag the parts of the HUD. Press Esc when you are done.";
        g.text(font, help, (width - font.width(help)) / 2, height / 2 - 4, 0xFFFFFFFF, true);
        Hud.drawAll(g, minecraft, true);
        Feature lit = held != null ? held : at(real(mx), real(my));
        if (lit != null) {
            int[] b = Hud.box(lit, Hud.scaled(width), Hud.scaled(height), minecraft, true);
            g.push(0, 0, Settings.hudSize / 100f);
            g.outline(b[0] - 1, b[1] - 1, b[2] + 2, b[3] + 2, Settings.theme.accent());
            g.pop();
        }
    }

    @Override
    public boolean mouseClicked(MouseButtonEvent event, boolean doubleClick) {
        held = event.button() == InputConstants.MOUSE_BUTTON_LEFT ? at(real(event.x()), real(event.y())) : null;
        if (held == null) {
            return super.mouseClicked(event, doubleClick);
        }
        int[] b = Hud.box(held, Hud.scaled(width), Hud.scaled(height), minecraft, true);
        grabX = real(event.x()) - b[0];
        grabY = real(event.y()) - b[1];
        return true;
    }

    @Override
    public boolean mouseDragged(MouseButtonEvent event, double dx, double dy) {
        if (held == null) {
            return super.mouseDragged(event, dx, dy);
        }
        int[] b = Hud.box(held, Hud.scaled(width), Hud.scaled(height), minecraft, true);
        Settings.POSITIONS.put(held, new float[] {share(real(event.x()) - grabX, Hud.scaled(width) - b[2]), share(real(event.y()) - grabY, Hud.scaled(height) - b[3])});
        return true;
    }

    /** From the screen to the scaled HUD. */
    private static double real(double at) {
        return at * 100 / Settings.hudSize;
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
        Compat.setScreen(minecraft, new MenuScreen());
    }
}
