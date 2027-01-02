package dev.piclient;

import java.util.ArrayDeque;
import net.minecraft.ChatFormatting;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;
import net.minecraft.world.item.ItemStack;

/** Keys, zoom and the other things that run while you play. */
public final class PiClient {
    private static final float ZOOM = 4f;
    private static final float MOST_ZOOM = 20f;
    private static final ArrayDeque<Long> LEFT = new ArrayDeque<>();
    private static final ArrayDeque<Long> RIGHT = new ArrayDeque<>();
    private static boolean sprinting;
    private static boolean dead;
    private static float zoom = 1f;
    private static float zoomGoal = ZOOM;
    private static long zoomTime;
    private static float fov = 70f;
    private static boolean toolLow;
    private static String flash = "";
    private static long flashUntil;

    private PiClient() {}

    public static void tick(Minecraft mc) {
        boolean playing = mc.player != null && Compat.screen(mc) == null;
        // Vanilla's own "sprint: toggle" option flips on every press, so leave that one alone
        boolean sprint = Feature.SPRINT.on() && playing && !mc.options.toggleSprint().get();
        if (sprint) {
            mc.options.keySprint.setDown(true);
        } else if (sprinting && !mc.options.toggleSprint().get()) {
            mc.options.keySprint.setDown(false);
        }
        sprinting = sprint;
        HudPresets.tick(mc);
        Places.tick(mc);
        FreeLook.tick(mc);
        Bodies.tick(mc);
        Postcard.tick(mc);
        View.tick(mc);
        Friends.tick(mc);
        Home.tick(mc);
        ServerMods.tick(mc);
        Where.tick(mc);
        Emotes.tick(mc);
        Lobby.tick(mc);
        Scene.tick(mc);
        Backstage.tick(mc);
        Enter.tick(mc);
        Enter.remember(mc);
        Capture.tick(mc);
        Props.tick(mc);
        Call.tick(mc);
        Voice.wanted = mc.options.soundDevice().get();
        Shared.tick(mc);
        Gifts.tick(mc);
        Clips.tick(mc);
        Video.tick(mc);
        Music.tick(mc);
        Hud.tick(mc);
        warnAboutTool(mc);
        Monitor.tick(mc);
        Benchmark.tick(mc);
        Tuner.tick(mc);
        Cooldown.tick(mc);
        Compat.setBloom(mc, Bloom.effect());
        boolean nowDead = mc.player != null && mc.player.isDeadOrDying();
        if (nowDead && !dead) {
            if (Feature.DEATH_COORDS.on()) {
                Compat.showMessage(mc, Component.literal(String.format("You died at %d %d %d",
                        mc.player.getBlockX(), mc.player.getBlockY(), mc.player.getBlockZ())));
            }
            if (Feature.DEATH_PLACE.on()) {
                Places.died(mc);
            }
        }
        dead = nowDead;
    }

    /** Once when a tool gets low, and again when you take it back into your hand. */
    private static void warnAboutTool(Minecraft mc) {
        ItemStack tool = mc.player == null ? ItemStack.EMPTY : mc.player.getMainHandItem();
        int left = tool.getMaxDamage() - tool.getDamageValue();
        boolean low = tool.isDamageableItem() && left <= Math.min(25, tool.getMaxDamage() / 10);
        if (low && !toolLow && Feature.LOW_TOOL.on()) {
            flash(tool.getHoverName().getString() + " is about to break: " + left + " left", 4);
        }
        toolLow = low;
    }

    public static Component withTime(Component message) {
        return Feature.CHAT_TIME.on() ? Component.literal("[" + Hud.clock() + "] ").withStyle(ChatFormatting.GRAY)
                .append(Component.empty().withStyle(ChatFormatting.WHITE).append(message)) : message;
    }

    /** Shows a line at the top of the screen for a moment. */
    static void flash(String text, int seconds) {
        flash = text;
        flashUntil = System.nanoTime() + seconds * 1_000_000_000L;
    }

    static String flash() {
        return System.nanoTime() - flashUntil < 0 ? flash : "";
    }

    /** Runs what the player put on this key. The game still gets the key as well. */
    public static void keyPressed(Minecraft mc, int key) {
        if (mc.player == null || Compat.screen(mc) != null) {
            return;
        }
        if (key == Settings.limpKey) {
            Bodies.toggle(mc);
        }
        if (key == Settings.pingKey) {
            Pings.press(mc);
        }
        if (key == Settings.shareKey) {
            Gifts.picture(mc);
        }
        if (key == Settings.placeKey) {
            flash("Saved " + Places.add(mc).name, 2);
        }
        for (Feature f : Feature.values()) {
            if (Settings.KEYS.getOrDefault(f, 0) != key) {
                continue;
            }
            if (f.tab == Feature.Tab.PERFORMANCE && (Tuner.busy() || Benchmark.running())) {
                continue; // it would spoil the measurement
            }
            f.set(!f.on());
            flash(f.title + (f.on() ? ": on" : ": off"), 2);
            Settings.save();
        }
    }

    /**
     * Opens the menu, the call, the music or the emotes. Returns true if the key press was used up: the game would hand it on to the new
     * screen, which closes with the same key. This listens for the press itself: at a low frame rate a quick tap is over
     * before the next frame could look at the keyboard.
     */
    public static boolean menuKeyPressed(Minecraft mc, int key, boolean repeat) {
        if (Lobby.open()) {
            return Lobby.key(mc, key, repeat);
        }
        if (key == Settings.clipKey && mc.player != null) {
            if (!repeat && Compat.screen(mc) == null) {
                Clips.press(mc);
                return true;
            }
            return repeat;
        }
        boolean menu = key == Settings.menuKey;
        boolean call = key == Settings.callKey;
        boolean music = key == Settings.musicKey;
        if (!menu && !call && !music && key != Settings.emoteKey || mc.player == null) {
            return false;
        }
        if (repeat) {
            Screen open = Compat.screen(mc);
            return menu ? open instanceof MenuScreen : call ? open instanceof CallScreen : music ? open instanceof MusicScreen : open instanceof EmoteScreen;
        }
        if (Compat.screen(mc) != null) {
            return false;
        }
        Compat.setScreen(mc, menu ? new MenuScreen() : call ? new CallScreen() : music ? new MusicScreen() : new EmoteScreen());
        return true;
    }

    public static boolean isDown(int key) {
        return key > 0 && Compat.isKeyDown(Minecraft.getInstance(), key);
    }

    /** Smoothly narrows the field of view while the zoom key is held. */
    public static float zoomed(float fov) {
        Minecraft mc = Minecraft.getInstance();
        boolean active = zooming(mc);
        long now = System.nanoTime();
        float step = Math.min(1f, (now - zoomTime) / 80_000_000f);
        zoomTime = now;
        zoom += ((active ? zoomGoal : 1f) - zoom) * step;
        if (!active && zoom < 1.01f) {
            zoom = 1f;
            zoomGoal = ZOOM;
        }
        PiClient.fov = fov / zoom;
        return PiClient.fov;
    }

    /** What the world was last drawn with, from top to bottom in degrees. */
    static float fov() {
        return fov;
    }

    private static boolean zooming(Minecraft mc) {
        return Feature.ZOOM.on() && mc.player != null && Compat.screen(mc) == null && isDown(Settings.zoomKey);
    }

    /** How much closer everything looks right now. The mouse gets slower by the same amount. */
    public static float zoom() {
        return zoom;
    }

    /** Scrolling while zoomed changes the zoom. Returns true if it did. */
    public static boolean scrolled(double amount) {
        if (amount == 0 || !zooming(Minecraft.getInstance())) {
            return false;
        }
        zoomGoal = Math.clamp(zoomGoal * (amount > 0 ? 1.25f : 0.8f), 1.5f, MOST_ZOOM);
        return true;
    }

    public static void clicked(boolean left) {
        (left ? LEFT : RIGHT).addLast(System.currentTimeMillis());
    }

    public static int clicksPerSecond(boolean left) {
        ArrayDeque<Long> clicks = left ? LEFT : RIGHT;
        long oldest = System.currentTimeMillis() - 1000;
        while (!clicks.isEmpty() && clicks.peekFirst() < oldest) {
            clicks.removeFirst();
        }
        return clicks.size();
    }

    /** Whether something this far from the camera should be left out. */
    public static boolean tooFar(Feature feature, double distanceSquared, double blocks) {
        return feature.on() && distanceSquared > blocks * blocks;
    }
}
