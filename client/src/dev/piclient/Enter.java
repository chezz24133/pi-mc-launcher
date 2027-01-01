package dev.piclient;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.LevelLoadingScreen;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.world.phys.Vec3;

/**
 * From the title screen straight into the world of its place: the menu fades, you get up, the camera flies into your
 * eyes, and then the real world is there. While that one loads, the place is still drawn over it.
 */
public final class Enter {
    private enum Step { OFF, FADE, WAIT, FLY }

    private static final double FADE = 0.45; // seconds
    private static final double FLY = 1.6;
    private static final double LONGEST = 5; // for getting up, or for the last parts of the world to be drawn
    static final double EYES = 1.62;

    private static Step step = Step.OFF;
    private static long since;
    private static long readySince;
    private static Place3d.Home home;
    private static boolean joined;
    private static boolean loaded; // the world can be shown
    private static boolean party;

    private static Backstage.Spot former;

    private Enter() {}

    /** Instead of what the game's loading screen shows. */
    public static void draw(Canvas g) {
        Lobby.enter(g);
    }

    public static boolean on() {
        return step != Step.OFF;
    }

    private static double passed() {
        return (System.nanoTime() - since) / 1e9;
    }

    private static void next(Step to) {
        step = to;
        since = System.nanoTime();
        Lobby.LOG.info("Lobby: entering the world, {}", to);
    }

    /** How much of the menu is still there. */
    static double menu() {
        return step == Step.OFF ? 1 : step == Step.FADE ? Math.max(0, 1 - passed() / FADE) : 0;
    }

    /** From 0 to 1: how far the camera is on its way. Slow at both ends. */
    static double way() {
        double t = step == Step.FLY ? Math.clamp((passed() / FLY - 0.15) / 0.85, 0, 1) : 0;
        return t * t * t * (t * (t * 6 - 15) + 10);
    }

    /** From 0 to 1: how far everyone has turned to look where the camera looks. */
    static double around() {
        double t = step == Step.FLY ? Math.clamp(passed() / FLY / 0.5, 0, 1) : 0;
        return t * t * (3 - 2 * t);
    }

    /** For the line at the bottom, if it takes long. */
    static boolean slow() {
        return step == Step.WAIT && !loaded && passed() > 1.5;
    }

    static void start(Minecraft mc) {
        home = Scene.home();
        if (on()) {
            return;
        }
        if (home == null) {
            PiClient.flash("This place is still loading", 3);
            return;
        }
        joined = false;
        loaded = false;
        readySince = 0;
        Map<UUID, Backstage.Spot> spots = new HashMap<>();
        double yaw = Math.toRadians(home.yaw());
        Lobby.places().forEach((who, place) -> // to the right, and away from the camera
                spots.put(who, new Backstage.Spot(home.dimension(), new Vec3(home.x() - Math.cos(yaw) * place[0] - Math.sin(yaw) * place[1], home.y(),
                        home.z() - Math.sin(yaw) * place[0] + Math.cos(yaw) * place[1]), home.yaw())));
        party = spots.size() > 1 && Friends.connected();
        Backstage.spots(spots, new Backstage.Spot(home.dimension(), new Vec3(home.x(), home.y(), home.z()), home.yaw()));
        next(Step.FADE);
    }

    static void tick(Minecraft mc) {
        if (!on()) {
            return;
        }
        Screen screen = Compat.screen(mc);
        if (!(screen instanceof TitleScreen) && !(screen instanceof LevelLoadingScreen)) { // it failed, and this says why
            stop();
            return;
        }
        if (step == Step.FADE && passed() > FADE) {
            next(Step.WAIT);
        }
        if (step == Step.WAIT && !joined) {
            if (Backstage.ready(home.world())) {
                joined = true;
                Backstage.join(mc);
            } else if (!Backstage.coming(home.world()) || passed() > 90) { // it has a question first
                String world = home.world();
                step = Step.OFF;
                if (MiniWorld.is(world)) {
                    Lobby.LOG.info("Lobby: could not enter the world");
                    PiClient.flash("The world for this place can't be made", 6);
                    return;
                }
                Lobby.LOG.info("Lobby: opening the world the usual way");
                mc.createWorldOpenFlows().openWorld(world, () -> Compat.setScreen(mc, new TitleScreen()));
            }
            return;
        }
        if (step == Step.WAIT && loaded && (Lobby.settled() || passed() > LONGEST)
                && (mc.levelRenderer.hasRenderedAllSections() || System.nanoTime() - readySince > LONGEST * 1e9)) {
            next(Step.FLY);
        }
    }

    /** Asked by the game's loading screen in each tick. True: it has to stay. */
    public static boolean holds(boolean ready) {
        if (!on()) {
            return false;
        }
        if (ready && !loaded) {
            loaded = true;
            readySince = System.nanoTime();
        }
        if (step != Step.FLY || passed() < FLY) {
            return true;
        }
        Minecraft mc = Minecraft.getInstance();
        stop();
        if (MiniWorld.is(home.world())) {
            PiClient.flash(Backstage.back() ? "Your mini world, as you left it" : "A mini world of this place. It is saved when you quit", 6);
        }
        if (party && mc.getSingleplayerServer() != null) {
            Friends.host(mc); // the leader's party comes along then
            if (!Friends.leads()) {
                Friends.notice("Your world is open for your party");
            }
        }
        return false;
    }

    private static void stop() {
        Lobby.LOG.info("Lobby: {}", step == Step.FLY ? "entered the world" : "could not enter the world");
        step = Step.OFF;
    }

    /** Where you were when you left this world, so that you find back. */
    public static void left(String dimension, Vec3 at) {
        if (home != null && MiniWorld.is(home.world())) {
            return; // nobody was there before
        }
        Minecraft.getInstance().execute(() -> former = new Backstage.Spot(dimension, at, 0));
    }

    static void remember(Minecraft mc) {
        if (former != null && mc.player != null && !on()) {
            Places.left(mc, former.dimension(), former.at());
            former = null;
        }
    }
}
