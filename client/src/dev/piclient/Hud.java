package dev.piclient;

import java.time.LocalTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Font;
import net.minecraft.client.multiplayer.PlayerInfo;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.network.chat.Component;
import net.minecraft.world.effect.MobEffectInstance;
import net.minecraft.world.entity.EquipmentSlot;
import net.minecraft.world.item.ItemStack;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;

/** The information Pi Client draws over the game. */
public final class Hud {
    private static final DateTimeFormatter TIME = DateTimeFormatter.ofPattern("HH:mm");
    private static final EquipmentSlot[] SLOTS = {
        EquipmentSlot.HEAD, EquipmentSlot.CHEST, EquipmentSlot.LEGS, EquipmentSlot.FEET, EquipmentSlot.MAINHAND
    };
    private static final String[] COMPASS_NAMES = {"S", "SW", "W", "NW", "N", "NE", "E", "SE"};
    private static final int COMPASS_HALF = 80;
    private static final int GRAPH_FRAMES = 90;
    private static final int GRAPH_HEIGHT = 30;
    /** The top of the graph. */
    private static final int GRAPH_MS = 100;
    private static final long STARTED = System.currentTimeMillis();
    private static double speed;
    private static double lastX;
    private static double lastZ;
    /** Made once per tick. The game often draws several frames in that time. */
    private static final Map<Feature, List<Line>> LINES = new EnumMap<>(Feature.class);

    private record Line(String text, int width) {}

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
        LINES.clear();
        for (Feature f : Feature.values()) {
            if (f.tab == Feature.Tab.HUD && f.on()) {
                LINES.put(f, lines(f, mc, false));
            }
        }
    }

    public static void draw(Canvas g) {
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || Compat.hudHidden(mc) || mc.debugEntries.isOverlayVisible()
                || Compat.screen(mc) instanceof MoveHudScreen) {
            return;
        }
        if (Feature.PLACES.on()) {
            Places.draw(g, mc);
        }
        Pings.draw(g, mc);
        drawAll(g, mc, false);
        Call.draw(g, mc);
        String hint = PiClient.flash();
        if (hint.isEmpty()) {
            hint = Benchmark.running() ? Benchmark.status() : Tuner.status();
        }
        if (hint.isEmpty() && !Settings.menuSeen) {
            hint = "Press " + MenuScreen.keyName(Settings.menuKey) + " for Pi Client";
        }
        if (!hint.isEmpty() && Compat.screen(mc) == null && !mc.options.keyPlayerList.isDown()) { // the Tab list is there
            int w = mc.font.width(hint);
            int x = (g.width() - w) / 2;
            g.fill(x - 4, 26, x + w + 4, 40, Settings.theme.panel());
            g.text(mc.font, hint, x, 29, Settings.theme.accent(), false);
        }
    }

    /** The HUD is laid out on a screen of this size and then scaled to fit the real one. */
    static int scaled(int size) {
        return size * 100 / Settings.hudSize;
    }

    static void drawAll(Canvas g, Minecraft mc, boolean example) {
        g.push(0, 0, Settings.hudSize / 100f);
        for (Feature f : Feature.values()) {
            if (f.tab == Feature.Tab.HUD && f.on()) {
                int[] box = box(f, scaled(g.width()), scaled(g.height()), mc, example);
                if (box != null) {
                    drawOne(f, g, mc, box, example);
                }
            }
        }
        g.pop();
    }

    /** {x, y, width, height}, or null if there is nothing to show. */
    static int[] box(Feature f, int screenW, int screenH, Minecraft mc, boolean example) {
        int w;
        int h;
        if (f == Feature.KEYSTROKES) {
            w = 58;
            h = 52;
        } else if (f == Feature.MOUSE) {
            w = 58;
            h = 26;
        } else if (f == Feature.COMPASS) {
            w = 2 * COMPASS_HALF + 1;
            h = 16;
        } else if (f == Feature.FRAME_GRAPH) {
            w = GRAPH_FRAMES + 4;
            h = GRAPH_HEIGHT + 4;
        } else if (f == Feature.MUSIC) {
            if (!Music.onHud(example)) {
                return null;
            }
            w = Music.HUD_W;
            h = Music.HUD_H;
        } else if (f == Feature.EFFECTS) {
            List<Line> lines = shown(f, mc, example);
            if (lines.isEmpty()) {
                return null;
            }
            w = 6;
            for (Line line : lines) {
                w = Math.max(w, line.width + 6);
            }
            h = 2 + 10 * lines.size();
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
            List<Line> lines = shown(f, mc, example);
            if (lines.isEmpty()) {
                return null;
            }
            w = lines.getFirst().width + (f == Feature.STREAMING ? 16 : 6);
            h = 12;
        }
        int freeW = Math.max(0, screenW - w);
        int freeH = Math.max(0, screenH - h);
        float[] at = Settings.POSITIONS.get(f);
        if (at != null) {
            return new int[] {Math.round(Math.clamp(at[0], 0f, 1f) * freeW), Math.round(Math.clamp(at[1], 0f, 1f) * freeH), w, h};
        }
        int keysY = Math.max(0, (screenH - 52) / 2 - 30); // clear of the chat
        if (f == Feature.KEYSTROKES) {
            return new int[] {freeW - 2, keysY, w, h};
        }
        if (f == Feature.MOUSE) {
            return new int[] {freeW - 2, Math.min(keysY + 54, freeH), w, h};
        }
        if (f == Feature.COMPASS) {
            return new int[] {freeW / 2, 2, w, h};
        }
        if (f == Feature.FRAME_GRAPH) {
            return new int[] {freeW - 2, Math.min(54, freeH), w, h}; // below the game's own effect icons
        }
        if (f == Feature.MUSIC) {
            return new int[] {2, Math.max(0, screenH / 2 - h), w, h}; // between the text parts and the chat
        }
        if (f == Feature.ARMOR) {
            boolean besideMouse = Feature.MOUSE.on() && !Settings.POSITIONS.containsKey(Feature.MOUSE);
            return new int[] {freeW - (besideMouse ? 64 : 2), Math.max(0, freeH - 40), w, h};
        }
        int line = 0; // the text parts stack up in the top left corner
        for (Feature other : Feature.values()) {
            if (other == f && f != Feature.EFFECTS) {
                break;
            }
            if (other.tab == Feature.Tab.HUD && other.on() && !Settings.POSITIONS.containsKey(other)
                    && other != Feature.KEYSTROKES && other != Feature.MOUSE && other != Feature.ARMOR && other != Feature.EFFECTS
                    && !shown(other, mc, example).isEmpty()) {
                line++;
            }
        }
        return new int[] {2, 2 + line * 13, w, h};
    }

    private static void drawOne(Feature f, Canvas g, Minecraft mc, int[] b, boolean example) {
        int x = b[0];
        int y = b[1];
        Font font = mc.font;
        Theme theme = Settings.theme;
        boolean shadow = Feature.HUD_SHADOW.on() && !(theme == Theme.LIGHT && Feature.HUD_BACK.on());
        if (f == Feature.KEYSTROKES) {
            key(g, font, mc.options.keyUp, "W", x + 20, y, 18, 16);
            key(g, font, mc.options.keyLeft, "A", x, y + 18, 18, 16);
            key(g, font, mc.options.keyDown, "S", x + 20, y + 18, 18, 16);
            key(g, font, mc.options.keyRight, "D", x + 40, y + 18, 18, 16);
            key(g, font, mc.options.keyJump, "Jump", x, y + 36, 58, 16);
            return;
        }
        if (f == Feature.MOUSE) {
            mouse(g, font, mc.options.keyAttack, "L", PiClient.clicksPerSecond(true), x, y);
            mouse(g, font, mc.options.keyUse, "R", PiClient.clicksPerSecond(false), x + 30, y);
            return;
        }
        if (f == Feature.COMPASS) {
            compass(g, mc, b);
            return;
        }
        if (f == Feature.MUSIC) {
            Music.drawHud(g, font, x, y, shadow);
            return;
        }
        if (f == Feature.FRAME_GRAPH) {
            graph(g, b);
            return;
        }
        if (f == Feature.EFFECTS) {
            g.fill(x, y, x + b[2], y + b[3], theme.hudBack());
            int row = y + 2;
            for (Line line : shown(f, mc, example)) {
                g.text(font, line.text, x + 3, row, theme.hudText(), shadow);
                row += 10;
            }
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
                g.text(font, label, x + 18, row + 4, low ? 0xFFFF5555 : Feature.HUD_COLOR.on() ? theme.accent() : 0xFFFFFFFF, true);
                row += 16;
            }
            if (row == y) {
                g.fill(x, y, x + b[2], y + b[3], theme.hudBack());
                g.text(font, "Armor", x + 3, y + 4, theme.hudText(), shadow);
            }
            return;
        }
        g.fill(x, y, x + b[2], y + b[3], theme.hudBack());
        if (f == Feature.STREAMING) {
            boolean live = example || Broadcast.live();
            int color = live ? 0xFFFF4040 : 0xFFFFC040; // yellow: on, but nobody gets pictures
            boolean dim = live && System.nanoTime() / 700_000_000L % 2 == 0;
            g.fill(x + 4, y + 4, x + 9, y + 9, dim ? 0xFFA02828 : color);
            x += 10;
        }
        g.text(font, shown(f, mc, example).getFirst().text, x + 3, y + 2, theme.hudText(), shadow);
    }

    /** One pixel for each degree, with the way you look in the middle. */
    private static void compass(Canvas g, Minecraft mc, int[] b) {
        Theme theme = Settings.theme;
        int middle = b[0] + COMPASS_HALF;
        float yaw = Compat.camera(mc).yRot();
        g.fill(b[0], b[1], b[0] + b[2], b[1] + b[3], theme.hudBack());
        for (int angle = 0; angle < 360; angle += 15) {
            int off = Math.round(turn(angle - yaw));
            String name = angle % 45 == 0 ? COMPASS_NAMES[angle / 45] : "";
            int half = Math.max(1, mc.font.width(name) / 2);
            if (Math.abs(off) + half > COMPASS_HALF) {
                continue;
            }
            if (name.isEmpty()) {
                g.fill(middle + off, b[1] + 5, middle + off + 1, b[1] + 9, theme.hudText());
            } else {
                g.text(mc.font, name, middle + off - half, b[1] + 3, angle % 90 == 0 ? theme.accent() : theme.hudText(), false);
            }
        }
        for (Places.Place place : Places.here()) {
            if (!place.shown || !place.inSight(mc)) {
                continue;
            }
            double angle = Math.toDegrees(Math.atan2(mc.player.getX() - place.x - 0.5, place.z + 0.5 - mc.player.getZ()));
            int off = Math.clamp(Math.round(turn((float) angle - yaw)), 1 - COMPASS_HALF, COMPASS_HALF - 1);
            g.fill(middle + off - 1, b[1] + 12, middle + off + 2, b[1] + 15, place.rgb());
        }
        g.fill(middle, b[1], middle + 1, b[1] + 2, theme.accent());
    }

    /** The shorter way around, from -180 to 180. */
    private static float turn(float degrees) {
        return degrees - 360f * Math.round(degrees / 360f);
    }

    /** The newest frame is on the right. The line is at 30 FPS. */
    private static void graph(Canvas g, int[] b) {
        g.fill(b[0], b[1], b[0] + b[2], b[1] + b[3], Settings.theme.hudBack());
        int bottom = b[1] + b[3] - 2;
        int accent = Settings.theme.accent();
        for (int i = 0; i < GRAPH_FRAMES; i++) {
            float ms = Monitor.frameMs(i);
            int height = Math.clamp(Math.round(ms * GRAPH_HEIGHT / GRAPH_MS), 0, GRAPH_HEIGHT);
            int x = b[0] + b[2] - 3 - i;
            g.fill(x, bottom - height, x + 1, bottom, ms > GRAPH_MS ? 0xFFFF5555 : accent);
        }
        int line = bottom - Math.round(1000f / 30 * GRAPH_HEIGHT / GRAPH_MS);
        g.fill(b[0] + 2, line, b[0] + b[2] - 2, line + 1, 0x60FFFFFF);
    }

    private static void key(Canvas g, Font font, KeyMapping key, String label, int x, int y, int w, int h) {
        int color = keyBack(g, key, x, y, w, h);
        g.text(font, label, x + (w - font.width(label)) / 2, y + 4, color, false);
    }

    /** One mouse button: its letter, with the clicks per second below. */
    private static void mouse(Canvas g, Font font, KeyMapping key, String label, int clicks, int x, int y) {
        int color = keyBack(g, key, x, y, 28, 26);
        g.text(font, label, x + (28 - font.width(label)) / 2, y + 4, color, false);
        String count = String.valueOf(clicks);
        g.text(font, count, x + (28 - font.width(count)) / 2, y + 15, color, false);
    }

    /** Lights up while the key is down. Returns the text color that goes with it. */
    private static int keyBack(Canvas g, KeyMapping key, int x, int y, int w, int h) {
        Theme theme = Settings.theme;
        int accent = theme.accent();
        g.fill(x, y, x + w, y + h, key.isDown() ? accent : theme.hudBack());
        return key.isDown() ? Theme.onTop(accent) : theme.hudText();
    }

    private static List<Line> shown(Feature f, Minecraft mc, boolean example) {
        return example ? lines(f, mc, true) : LINES.getOrDefault(f, List.of());
    }

    private static List<Line> lines(Feature f, Minecraft mc, boolean example) {
        List<Line> lines = new ArrayList<>();
        if (f == Feature.EFFECTS) {
            for (String text : effects(mc, example)) {
                lines.add(new Line(text, mc.font.width(text)));
            }
            return lines;
        }
        String text = text(f, mc, example);
        if (text != null) {
            lines.add(new Line(text, mc.font.width(text)));
        }
        return lines;
    }

    private static List<String> effects(Minecraft mc, boolean example) {
        List<String> lines = new ArrayList<>();
        for (MobEffectInstance effect : mc.player.getActiveEffects()) {
            if (!effect.showIcon()) {
                continue; // the game hides it on purpose
            }
            String level = effect.getAmplifier() > 0 ? " " + (effect.getAmplifier() + 1) : "";
            int seconds = effect.getDuration() / 20;
            String left = effect.isInfiniteDuration() ? "" : String.format(Locale.ROOT, " %d:%02d", seconds / 60, seconds % 60);
            lines.add(effect.getEffect().value().getDisplayName().getString() + level + left);
        }
        if (lines.isEmpty() && example) {
            lines.add("Potion effects");
        }
        return lines;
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
            case CLOCK -> clock();
            case SESSION -> {
                long minutes = (System.currentTimeMillis() - STARTED) / 60_000;
                yield String.format(Locale.ROOT, "Played %d:%02d", minutes / 60, minutes % 60);
            }
            case MEMORY -> {
                Runtime rt = Runtime.getRuntime();
                yield (rt.totalMemory() - rt.freeMemory() >> 20) + " / " + (rt.maxMemory() >> 20) + " MB";
            }
            case HEAT -> {
                Monitor.Health now = Monitor.health();
                if (now.celsius() < 0) {
                    yield example ? "50 \u00b0C" : null;
                }
                yield now.celsius() + " \u00b0C" + (now.mhz() > 0 ? String.format(Locale.ROOT, ", %.1f GHz", now.mhz() / 1000.0) : "")
                        + (now.slowed() ? ", too hot!" : now.lowPower() ? ", weak power!" : "");
            }
            case BIOME -> mc.level.getBiome(p.blockPosition()).unwrapKey()
                    .map(key -> Component.translatable(key.identifier().toLanguageKey("biome")).getString()).orElse(null);
            case DAY -> {
                long time = Compat.dayTime(mc);
                long minutes = Math.floorMod(time + 6000, 24000L) * 60 / 1000; // a day starts at 6:00
                yield String.format(Locale.ROOT, "Day %d, %02d:%02d", time / 24000 + 1, minutes / 60, minutes % 60);
            }
            case TARGET -> mc.hitResult instanceof BlockHitResult hit && hit.getType() == HitResult.Type.BLOCK
                    ? mc.level.getBlockState(hit.getBlockPos()).getBlock().getName().getString()
                    : example ? "Block" : null;
            case LIGHT -> "Light " + mc.level.getBrightness(LightLayer.BLOCK, p.blockPosition())
                    + ", sky " + mc.level.getBrightness(LightLayer.SKY, p.blockPosition());
            case NETHER -> {
                if (mc.level.dimension() == Level.NETHER) {
                    yield "Overworld " + p.getBlockX() * 8 + " " + p.getBlockZ() * 8;
                }
                yield mc.level.dimension() == Level.OVERWORLD
                        ? "Nether " + Math.floorDiv(p.getBlockX(), 8) + " " + Math.floorDiv(p.getBlockZ(), 8)
                        : example ? "Nether 0 0" : null;
            }
            case HELD -> {
                ItemStack held = p.getMainHandItem();
                if (held.isEmpty() || !held.isStackable()) {
                    yield example ? "Item: 0" : null;
                }
                int count = 0;
                for (int i = 0; i < p.getInventory().getContainerSize(); i++) {
                    ItemStack stack = p.getInventory().getItem(i);
                    count += stack.is(held.getItem()) ? stack.getCount() : 0;
                }
                yield held.getHoverName().getString() + ": " + count;
            }
            case SLOTS -> {
                long free = p.getInventory().getNonEquipmentItems().stream().filter(ItemStack::isEmpty).count();
                yield free == 1 ? "1 free slot" : free + " free slots";
            }
            case SATURATION -> String.format(Locale.ROOT, "Saturation %.1f", p.getFoodData().getSaturationLevel());
            case STREAMING -> example ? "LIVE: OBS" : Broadcast.light().isEmpty() ? null : Broadcast.light();
            default -> null;
        };
    }

    static String clock() {
        return LocalTime.now().format(TIME);
    }

    private static String direction(float yaw) {
        String[] names = {"South", "South-west", "West", "North-west", "North", "North-east", "East", "South-east"};
        return "Facing " + names[Math.floorMod(Math.round(yaw / 45f), 8)];
    }
}
