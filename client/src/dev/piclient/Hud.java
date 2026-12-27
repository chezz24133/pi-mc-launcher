package dev.piclient;

import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.util.Locale;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.multiplayer.PlayerInfo;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.ItemStack;

/** The information Pi Client draws over the game. */
public final class Hud {
    public static final int WHITE = 0xFFFFFFFF;
    public static final int ACCENT = 0xFFFF8A3D;
    private static final int BACK = 0x80000000;
    private static final DateTimeFormatter TIME = DateTimeFormatter.ofPattern("HH:mm");
    private static final EquipmentSlot[] SLOTS = {
        EquipmentSlot.HEAD, EquipmentSlot.CHEST, EquipmentSlot.LEGS, EquipmentSlot.FEET, EquipmentSlot.MAINHAND
    };
    private static final long STARTED = System.currentTimeMillis();
    private static double speed;
    private static double lastX;
    private static double lastZ;

    private Hud() {}

    static void tick(Minecraft mc) {
        LocalPlayer player = mc.player;
        if (player == null) {
            return;
        }
        double now = Math.hypot(player.getX() - lastX, player.getZ() - lastZ) * 20;
        lastX = player.getX();
        lastZ = player.getZ();
        speed = now > 200 ? 0 : speed * 0.7 + now * 0.3; // a jump that big is a teleport
    }

    public static void draw(GuiGraphicsExtractor g) {
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || mc.gui.hud.isHidden() || mc.debugEntries.isOverlayVisible()
                || mc.gui.screen() instanceof MoveHudScreen) {
            return;
        }
        drawAll(g, mc, false);
        if (!Settings.menuSeen && mc.gui.screen() == null) {
            String hint = "Press " + MenuScreen.keyName(Settings.menuKey) + " for Pi Client";
            int w = mc.font.width(hint);
            int x = (g.guiWidth() - w) / 2;
            g.fill(x - 4, 26, x + w + 4, 40, BACK);
            g.text(mc.font, hint, x, 29, ACCENT);
        }
    }

    static void drawAll(GuiGraphicsExtractor g, Minecraft mc, boolean example) {
        for (Feature f : Feature.values()) {
            if (f.tab == Feature.Tab.HUD && f.on()) {
                int[] box = box(f, g.guiWidth(), g.guiHeight(), mc, example);
                if (box != null) {
                    drawOne(f, g, mc, box, example);
                }
            }
        }
    }

    /** {x, y, width, height}, or null if there is nothing to show. */
    static int[] box(Feature f, int screenW, int screenH, Minecraft mc, boolean example) {
        int w;
        int h;
        if (f == Feature.KEYSTROKES) {
            w = 58;
            h = 52;
        } else if (f == Feature.ARMOR) {
            int rows = 0;
            for (EquipmentSlot slot : SLOTS) {
                rows += mc.player.getItemBySlot(slot).isEmpty() ? 0 : 1;
            }
            if (rows == 0 && !example) {
                return null;
            }
            w = 46;
            h = 16 * Math.max(rows, 1);
        } else {
            String text = text(f, mc, example);
            if (text == null) {
                return null;
            }
            w = mc.font.width(text) + 6;
            h = 12;
        }
        int freeW = Math.max(0, screenW - w);
        int freeH = Math.max(0, screenH - h);
        float[] at = Settings.POSITIONS.get(f);
        if (at != null) {
            return new int[] {Math.round(Math.clamp(at[0], 0f, 1f) * freeW), Math.round(Math.clamp(at[1], 0f, 1f) * freeH), w, h};
        }
        if (f == Feature.KEYSTROKES) {
            return new int[] {freeW - 2, Math.max(0, freeH / 2 - 30), w, h}; // clear of the chat
        }
        if (f == Feature.ARMOR) {
            return new int[] {freeW - 2, Math.max(0, freeH - 40), w, h};
        }
        int line = 0; // the text parts stack up in the top left corner
        for (Feature other : Feature.values()) {
            if (other == f) {
                break;
            }
            if (other.tab == Feature.Tab.HUD && other.on() && !Settings.POSITIONS.containsKey(other)
                    && text(other, mc, example) != null) {
                line++;
            }
        }
        return new int[] {2, 2 + line * 13, w, h};
    }

    private static void drawOne(Feature f, GuiGraphicsExtractor g, Minecraft mc, int[] b, boolean example) {
        int x = b[0];
        int y = b[1];
        Font font = mc.font;
        if (f == Feature.KEYSTROKES) {
            key(g, font, mc.options.keyUp, "W", x + 20, y, 18, 16);
            key(g, font, mc.options.keyLeft, "A", x, y + 18, 18, 16);
            key(g, font, mc.options.keyDown, "S", x + 20, y + 18, 18, 16);
            key(g, font, mc.options.keyRight, "D", x + 40, y + 18, 18, 16);
            key(g, font, mc.options.keyJump, "Jump", x, y + 36, 58, 16);
            return;
        }
        if (f == Feature.ARMOR) {
            int row = y;
            for (EquipmentSlot slot : SLOTS) {
                ItemStack stack = mc.player.getItemBySlot(slot);
                if (stack.isEmpty()) {
                    continue;
                }
                g.item(stack, x, row);
                String label = stack.isDamageableItem()
                        ? String.valueOf(stack.getMaxDamage() - stack.getDamageValue())
                        : stack.getCount() > 1 ? String.valueOf(stack.getCount()) : "";
                boolean low = stack.isDamageableItem() && stack.getDamageValue() > stack.getMaxDamage() * 0.9;
                g.text(font, label, x + 18, row + 4, low ? 0xFFFF5555 : WHITE);
                row += 16;
            }
            if (row == y) {
                g.fill(x, y, x + b[2], y + b[3], BACK);
                g.text(font, "Armor", x + 3, y + 4, WHITE);
            }
            return;
        }
        g.fill(x, y, x + b[2], y + b[3], BACK);
        g.text(font, text(f, mc, example), x + 3, y + 2, WHITE);
    }

    private static void key(GuiGraphicsExtractor g, Font font, KeyMapping key, String label, int x, int y, int w, int h) {
        boolean down = key.isDown();
        g.fill(x, y, x + w, y + h, down ? 0xC0FFFFFF : BACK);
        g.text(font, label, x + (w - font.width(label)) / 2, y + 4, down ? 0xFF202020 : WHITE, false);
    }

    private static String text(Feature f, Minecraft mc, boolean example) {
        LocalPlayer p = mc.player;
        return switch (f) {
            case FPS -> mc.getFps() + " FPS";
            case COORDS -> String.format(Locale.ROOT, "XYZ %.0f %.0f %.0f", Math.floor(p.getX()), Math.floor(p.getY()), Math.floor(p.getZ()));
            case DIRECTION -> direction(p.getYRot());
            case PING -> {
                PlayerInfo info = mc.getConnection() == null || mc.isLocalServer() ? null : mc.getConnection().getPlayerInfo(p.getUUID());
                yield info != null ? info.getLatency() + " ms" : example ? "0 ms" : null;
            }
            case SPEED -> String.format(Locale.ROOT, "%.1f blocks/s", speed);
            case CPS -> PiClient.clicksPerSecond(true) + " | " + PiClient.clicksPerSecond(false) + " CPS";
            case CLOCK -> LocalTime.now().format(TIME);
            case SESSION -> {
                long minutes = (System.currentTimeMillis() - STARTED) / 60_000;
                yield String.format(Locale.ROOT, "Played %d:%02d", minutes / 60, minutes % 60);
            }
            case MEMORY -> {
                Runtime rt = Runtime.getRuntime();
                yield (rt.totalMemory() - rt.freeMemory() >> 20) + " / " + (rt.maxMemory() >> 20) + " MB";
            }
            default -> null;
        };
    }

    private static String direction(float yaw) {
        String[] names = {"South", "South-west", "West", "North-west", "North", "North-east", "East", "South-east"};
        return "Facing " + names[Math.floorMod(Math.round(yaw / 45f), 8)];
    }
}
