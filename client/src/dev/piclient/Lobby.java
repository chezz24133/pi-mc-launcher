package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import dev.piclient.mixin.ScreenAccessor;
import dev.piclient.mixin.WidgetAccessor;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Minecraft;
import net.minecraft.client.MouseHandler;
import net.minecraft.client.gui.Font;
import net.minecraft.client.gui.components.AbstractWidget;
import net.minecraft.client.gui.components.PlainTextButton;
import net.minecraft.client.gui.components.Renderable;
import net.minecraft.client.gui.components.events.GuiEventListener;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.client.renderer.PlayerSkinRenderCache;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.resources.DefaultPlayerSkin;
import net.minecraft.network.chat.Component;
import net.minecraft.network.chat.contents.TranslatableContents;
import net.minecraft.world.entity.player.PlayerSkin;
import net.minecraft.world.item.component.ResolvableProfile;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * The title screen as a place where you and your party stand. It is still the game's own screen: this only moves its
 * buttons, draws them another way, and puts the buttons that other mods added into a column of their own.
 */
public final class Lobby {
    static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    private static final boolean NAKED = TEST && Boolean.getBoolean("piclient.test.naked"); // to see what the body underneath is good for
    private static final boolean UNLIKE = TEST && Boolean.getBoolean("piclient.test.apart"); // the same for how both keep together
    private static final int EDGE = 8;
    private static final int BIG_W = 132;
    private static final int BIG_H = 26;
    private static final int SMALL = 15;
    private static final int MOST_WIDE = 220; // what is wider than this is not a button that can be moved
    /** For whoever has no favorite emotes. */
    private static final List<String> USUAL = List.of("wave", "pixel_bounce", "backflip", "disco_miner", "clap", "jelly_legs");
    private static final boolean METEOR = FabricLoader.getInstance().isModLoaded("meteor-client"); // writes at the top right
    private static final double APART = 0.95; // blocks between two players
    private static final double BACK = 0.6; // and between two rows
    private static final double NEAREST = 0.75; // blocks from the camera
    /** The game's own buttons for the column, in this order. */
    private static final List<String> SIDE_KEYS = List.of("menu.options", "menu.online", "options.language", "options.accessibility",
            "accessibility.onboarding.accessibility.button", "gui.friends", "menu.resetdemo", "menu.quit");

    /** One player to draw. under: the same without the outer skin, drawn first, or a see-through sleeve could hide the arm in it. x, y and z: where the middle of the body is, in blocks. middle: how high that is above the feet. */
    public record Actor(AvatarRenderState state, AvatarRenderState under, float x, float y, float z, float middle) {}

    private static final class Figure {
        final UUID uuid;
        final CompletableFuture<Optional<PlayerSkin>> skin;
        final AvatarRenderState state = new AvatarRenderState();
        final AvatarRenderState under = new AvatarRenderState();
        final Doll doll;
        String id;
        String name;
        String status = "";
        int row;
        float posed; // how the body stood in a photo, before the camera went around it

        Figure(Minecraft mc, UUID uuid, String id, String name, Doll doll) {
            this.uuid = uuid;
            this.id = id;
            this.name = name;
            this.doll = doll;
            ResolvableProfile profile = Emotes.isMe(uuid) ? ResolvableProfile.createResolved(mc.getGameProfile()) : ResolvableProfile.createUnresolved(uuid);
            skin = mc.playerSkinRenderCache().lookup(profile).thenApply(found -> found.map(PlayerSkinRenderCache.RenderInfo::playerSkin));
        }

        PlayerSkin skin() {
            try {
                return skin.getNow(Optional.empty()).orElseGet(() -> DefaultPlayerSkin.get(uuid));
            } catch (RuntimeException e) { // could not be downloaded
                return DefaultPlayerSkin.get(uuid);
            }
        }
    }

    private enum Look { BIG, BIGGEST, SMALL, CHIP }

    /** A button that is drawn here instead of by itself. */
    private record Place(AbstractWidget widget, Look look) {}

    private static final Map<UUID, Figure> FIGURES = new LinkedHashMap<>();
    private static final List<Place> PLACES = new ArrayList<>();
    private static final List<AbstractWidget> CHIPS = new ArrayList<>(); // for emotes, along the bottom
    private static final Layer LAYER = new Layer() {
        @Override
        protected void draw(Canvas g, int mouseX, int mouseY) {
            Lobby.draw(g, mouseX, mouseY);
        }
    };
    private static net.minecraft.client.gui.components.Button play; // the place itself
    private static net.minecraft.client.gui.components.Button voice;
    private static net.minecraft.client.gui.components.Button mic;
    private static net.minecraft.client.gui.components.Button friends;
    private static List<GuiEventListener> arranged = List.of();
    private static int side = 92; // width of the column on the left, as wide as its longest text
    private static AbstractWidget essential; // the stand-in for its player
    private static int modsAt; // where the column of the other mods begins, or 0
    private static boolean broken;
    private static long drawnAt;
    private static boolean came;
    private static boolean playable;

    // The mouse
    private static double realX; // also over a menu of Essential, which tells everyone else that the mouse is far away
    private static double realY;
    private static Figure held;
    private static Figure turning;
    private static long pressedAt;
    private static int pressedX;
    private static int pressedY;
    private static int lastX;
    private static double farthest;
    private static boolean leftDown;
    private static boolean rightDown;

    private Lobby() {}

    public static boolean on() {
        return Feature.LOBBY.on() && !broken;
    }

    /** It is what you see right now. */
    public static boolean open() {
        Minecraft mc = Minecraft.getInstance();
        return on() && mc.level == null && Compat.screen(mc) instanceof TitleScreen;
    }

    /** The usual title screen is better than none. */
    public static void failed(RuntimeException e) {
        if (!broken) {
            broken = true;
            LOG.warn("Lobby: can't draw players, probably because of another mod. The usual title screen is back", e);
            Minecraft mc = Minecraft.getInstance();
            mc.execute(() -> {
                if (Compat.screen(mc) instanceof TitleScreen) {
                    Compat.setScreen(mc, new TitleScreen());
                }
            });
        }
    }

    // Buttons

    /** Real buttons of the game, so that the keyboard and the narrator find them too. */
    public static List<net.minecraft.client.gui.components.Button> buttons(Minecraft mc) {
        List<net.minecraft.client.gui.components.Button> list = new ArrayList<>();
        CHIPS.clear();
        arranged = List.of();
        list.add(play = button("Play here", () -> Enter.start(mc)));
        list.add(friends = button("Friends", () -> Compat.setScreen(mc, new FriendsScreen())));
        list.add(button("Emotes", () -> Compat.setScreen(mc, new EmoteScreen())));
        list.add(button("Face", () -> Compat.setScreen(mc, new FaceScreen(null))));
        list.add(button("Place", () -> Compat.setScreen(mc, new ScenesScreen(Compat.screen(mc)))));
        list.add(button("Photo", () -> Compat.setScreen(mc, new PhotoScreen())));
        list.add(voice = button("Party voice", Lobby::talk));
        list.add(mic = button("Mute", () -> Call.mic(!Call.mic)));
        list.add(button("Pi Client", () -> Compat.setScreen(mc, new MenuScreen())));
        for (Emote emote : favorites()) {
            if (CHIPS.size() < 9) {
                net.minecraft.client.gui.components.Button chip = button(emote.title(), () -> dance(mc, emote));
                CHIPS.add(chip);
                list.add(chip);
            }
        }
        return list;
    }

    private static net.minecraft.client.gui.components.Button button(String label, Runnable click) {
        return net.minecraft.client.gui.components.Button.builder(Component.literal(label), b -> click.run()).build();
    }

    private static void talk() {
        if (Call.active()) {
            Call.hangUp();
        } else {
            Friends.send("voice", "on", true);
        }
    }

    private static void dance(Minecraft mc, Emote emote) {
        if (Emotes.dances(Emotes.me())) {
            Emotes.stop(mc);
        }
        Emotes.start(mc, emote);
    }

    private static String key(AbstractWidget w) {
        return w.getMessage().getContents() instanceof TranslatableContents text ? text.getKey() : "";
    }

    private static void put(AbstractWidget w, int x, int y, int width, int height, Look look, List<Renderable> drawn) {
        w.setRectangle(width, height, x, y);
        drawn.remove(w);
        PLACES.add(new Place(w, look));
    }

    /** Gives every button its place. Again whenever another mod added or removed one. */
    public static void arrange(Screen screen) {
        List<Renderable> drawn = ((ScreenAccessor) screen).piclient$renderables();
        drawn.remove(LAYER);
        PLACES.clear();
        int w = screen.width;
        int h = screen.height;
        List<AbstractWidget> side = new ArrayList<>();
        List<AbstractWidget> mods = new ArrayList<>();
        List<AbstractWidget> top = new ArrayList<>();
        AbstractWidget social = null; // a button of Essential, and how many messages wait there
        AbstractWidget unread = null;
        int bigY = h - 14 - 2 * BIG_H - 4;
        for (GuiEventListener child : screen.children()) {
            if (!(child instanceof AbstractWidget widget)) {
                continue; // a list or something else that no one could move
            }
            String key = key(widget);
            String text = widget.getMessage().getString();
            if (widget == play) {
                put(widget, playable ? w - EDGE - BIG_W : -200, bigY - BIG_H - 4, BIG_W, BIG_H, Look.BIGGEST, drawn);
            } else if (key.equals("menu.singleplayer") || key.equals("menu.playdemo")) {
                put(widget, w - EDGE - BIG_W, bigY, BIG_W, BIG_H, playable ? Look.BIG : Look.BIGGEST, drawn);
            } else if (key.equals("menu.multiplayer")) {
                put(widget, w - EDGE - BIG_W, bigY + BIG_H + 4, BIG_W, BIG_H, Look.BIG, drawn);
            } else if (SIDE_KEYS.stream().anyMatch(key::startsWith)) {
                side.add(widget);
            } else if (CHIPS.contains(widget)) {
                continue;
            } else if (widget == voice || widget == mic || widget == friends || text.equals("Emotes") || text.equals("Face") || text.equals("Place") || text.equals("Photo")) {
                top.add(widget);
            } else if (key.isEmpty() && text.equals("Pi Client")) {
                side.addFirst(widget);
            } else if (text.startsWith("<essential_")) {
                // Essential offers these stand-ins so that others can move or hide its parts. Its own player would stand
                // in the middle of the party, and the button for the wardrobe is there twice
                if (widget.getClass().getSimpleName().equals("UIPlayerProxy") || text.equals("<essential_wardrobe_2>") || text.equals("<essential_beta>") || text.equals("<essential_update>")) {
                    ((WidgetAccessor) widget).piclient$visible(false);
                    if (text.equals("<essential_player>")) {
                        essential = widget;
                    }
                    if (TEST) {
                        LOG.info("Lobby: hidden {}", text);
                    }
                    continue;
                }
                if (text.equals("<essential_message>")) {
                    unread = widget;
                    continue;
                }
                if (text.equals("<essential_social>")) {
                    social = widget;
                }
                if (widget.getHeight() == 20) {
                    widget.setWidth(20); // only an icon
                }
                mods.add(widget);
            } else if (widget instanceof PlainTextButton) {
                widget.setPosition(w - widget.getWidth() - 2, h - 10); // the copyright, a link to the credits
            } else if (widget.getWidth() <= MOST_WIDE && widget.getHeight() <= 40) {
                mods.add(widget);
            }
        }
        side.sort((a, b) -> Integer.compare(order(a), order(b)));
        Font font = Minecraft.getInstance().font;
        int longest = side.stream().mapToInt(b -> font.width(label(b))).max().orElse(0) + 12;
        Lobby.side = Math.clamp(longest, 84, Math.max(84, w / 4));
        int y = 40;
        for (AbstractWidget widget : side) {
            put(widget, EDGE, y, Lobby.side, SMALL, Look.SMALL, drawn);
            y += SMALL + 2;
        }
        int right = w - EDGE;
        int topY = METEOR ? EDGE + 10 : EDGE;
        for (AbstractWidget widget : top) {
            int width = Math.max(font.width(widget.getMessage()), widget == voice ? font.width("Leave voice") : widget == mic ? font.width("Unmute") : 0) + 14;
            if (right - width < EDGE + Lobby.side + 20) {
                right = w - EDGE;
                topY += SMALL + 4;
            }
            right -= width;
            put(widget, right, topY, width, SMALL + 2, Look.CHIP, drawn);
            right -= 4;
        }
        mods(mods, y + 14, h - 14);
        if (unread != null && social != null) {
            unread.setPosition(social.getX() + 13, social.getY() - 3); // on its corner
        }
        modsAt = mods.isEmpty() ? 0 : y + 4;
        int chipX = EDGE + Lobby.side + 10;
        int free = w - EDGE - BIG_W - 10 - chipX;
        int fit = 0;
        int used = -4;
        while (fit < CHIPS.size() && used + 4 + chip(font, CHIPS.get(fit)) <= free) {
            used += 4 + chip(font, CHIPS.get(fit++));
        }
        int chipAt = chipX + (free - used) / 2;
        for (int i = 0; i < CHIPS.size(); i++) {
            int width = chip(font, CHIPS.get(i));
            put(CHIPS.get(i), i < fit ? chipAt : -200, h - 14 - SMALL - 2, width, SMALL + 2, Look.CHIP, drawn);
            CHIPS.get(i).active = i < fit; // or the keyboard would find it out there
            chipAt += width + 4;
        }
        drawn.addFirst(LAYER); // behind the buttons of other mods
        arranged = List.copyOf(screen.children());
        if (TEST) {
            PLACES.forEach(p -> LOG.info("Lobby button: {} {} {}", p.widget.getMessage().getString(), p.widget.getX() + p.widget.getWidth() / 2,
                    p.widget.getY() + p.widget.getHeight() / 2));
            mods.forEach(m -> LOG.info("Lobby mod button: {} {} {}", m.getMessage().getString(), m.getX() + m.getWidth() / 2, m.getY() + m.getHeight() / 2));
        }
    }

    private static int chip(Font font, AbstractWidget emote) {
        return Math.max(44, font.width(emote.getMessage()) + 12);
    }

    private static String label(AbstractWidget widget) {
        return widget.getMessage().getString().replaceAll("(\\.\\.\\.|\u2026)$", "");
    }

    /**
     * Right before the title screen is drawn. Not earlier: other mods look for the game's buttons while the screen
     * is made, and add theirs next to them.
     */
    public static void ready(Screen screen) {
        boolean can = Scene.home() != null;
        if (play != null) {
            play.active = can;
        }
        if (Enter.on()) {
            for (GuiEventListener child : screen.children()) {
                if (child instanceof AbstractWidget widget) {
                    widget.setAlpha((float) Math.max(0.02, Enter.menu())); // also those of other mods
                    if (Enter.menu() < 0.05) {
                        ((WidgetAccessor) widget).piclient$visible(false);
                    }
                }
            }
            return;
        }
        if (on() && (can != playable || !screen.children().equals(arranged))) {
            playable = can;
            essential = null;
            arrange(screen);
        }
        if (on() && essential != null && EssentialBar.remove(essential) && TEST) { // it can come later than its stand-ins
            LOG.info("Lobby: Essential's left side is gone");
        }
    }

    private static int order(AbstractWidget widget) {
        String key = key(widget);
        for (int i = 0; i < SIDE_KEYS.size(); i++) {
            if (key.startsWith(SIDE_KEYS.get(i))) {
                return i;
            }
        }
        return -1;
    }

    /** Wide ones below each other, small ones with only an icon side by side. They keep their own look. */
    private static void mods(List<AbstractWidget> mods, int top, int bottom) {
        int x = EDGE;
        int y = top;
        int column = EDGE;
        int row = 0;
        for (AbstractWidget widget : mods) {
            if (widget.getWidth() > side) {
                widget.setWidth(side);
            }
            if (x > column && x + widget.getWidth() > column + side) {
                x = column;
                y += row + 2;
                row = 0;
            }
            if (y + widget.getHeight() > bottom && y > top) { // the next column
                column += side + 4;
                x = column;
                y = top;
                row = 0;
            }
            widget.setPosition(x, y);
            x += widget.getWidth() + 2;
            row = Math.max(row, widget.getHeight());
        }
    }

    // Players

    private static void cast(Minecraft mc) {
        Set<UUID> here = new HashSet<>();
        List<Friends.Person> party = Friends.state.party;
        UUID me = Emotes.me();
        here.add(me);
        Figure own = FIGURES.get(me);
        if (own == null) {
            Doll doll = new Doll(0, 0);
            FIGURES.put(me, own = new Figure(mc, me, "", mc.getUser().getName(), doll));
            if (!came) {
                came = true;
                doll.y = 3.4;
                doll.fall();
            }
        }
        own.id = Friends.me;
        int number = 0;
        for (Friends.Person person : party) {
            if (person.id.equals(Friends.me)) {
                continue;
            }
            number++;
            int row = (number + 1) / 2;
            double home = (number % 2 == 1 ? 1 : -1) * row * APART;
            UUID id = Friends.uuid(person.id);
            here.add(id);
            Figure figure = FIGURES.get(id);
            if (figure == null) {
                FIGURES.put(id, figure = new Figure(mc, id, person.id, person.name, new Doll(Math.copySign(own.doll.wide + 0.6, home), home)));
            }
            figure.name = person.name;
            figure.doll.home = home;
            figure.row = row;
            figure.status = switch (person.status) {
                case "hosting" -> "hosting a world";
                case "launcher" -> "in the launcher";
                default -> "";
            };
        }
        FIGURES.keySet().retainAll(here);
        if (held != null && !FIGURES.containsValue(held)) {
            held = null;
        }
    }

    static void tick(Minecraft mc) {
        if (!open() || Enter.on()) {
            if (held != null) {
                held.doll.drop();
                held = null;
            }
            turning = null;
            return;
        }
        cast(mc);
        if (friends != null) {
            int waiting = Friends.waiting();
            friends.setMessage(Component.literal(waiting > 0 ? "Friends " + waiting : "Friends"));
            voice.setMessage(Component.literal(!Call.active() ? "Party voice" : Call.party() ? "Leave voice" : "Hang up"));
            voice.active = Feature.CALLS.on() && (Call.active() || !Friends.state.party.isEmpty());
            mic.setMessage(Component.literal(Call.mic ? "Mute" : "Unmute"));
            mic.active = Call.active();
        }
    }

    /** Pixels for a block. */
    private static float scale(int w, int h) {
        double widest = (FIGURES.size() / 2) * APART + 0.5;
        return (float) Math.min((floor(h) - 30) / 2.95, (w / 2.0 - side - EDGE) / Math.max(widest, 0.8));
    }

    private static int floor(int h) {
        return h - Math.max(46, h / 5);
    }

    /** Without the title screen, on the way into the world. */
    static void enter(Canvas g) {
        draw(g, g.width() / 2, g.height() / 2);
    }

    /** Where everyone belongs: how far to the right, and how far back. */
    static Map<UUID, double[]> places() {
        Map<UUID, double[]> places = new LinkedHashMap<>();
        FIGURES.values().forEach(f -> places.put(f.uuid, new double[] {f.doll.home, f.row * BACK}));
        return places;
    }

    static boolean settled() {
        return FIGURES.values().stream().allMatch(f -> f.doll.settled());
    }

    private static void draw(Canvas whole, int seenX, int seenY) {
        Minecraft mc = Minecraft.getInstance();
        Font font = mc.font;
        boolean away = seenX < -10_000;
        int mx = away ? (int) MouseHandler.getScaledXPos(mc.getWindow(), realX) : seenX;
        int my = away ? (int) MouseHandler.getScaledYPos(mc.getWindow(), realY) : seenY;
        boolean entering = Enter.on();
        double turn = Enter.around();
        Canvas g = whole.fading(Enter.menu());
        Theme theme = Settings.theme;
        int w = g.width();
        int h = g.height();
        if (FIGURES.isEmpty()) {
            cast(mc);
        }
        float scale = scale(w, h);
        int floor = floor(h);
        double toX = (mx - w / 2.0) / scale;
        double toY = (floor - my) / scale;
        if (entering && held != null) {
            held.doll.drop();
            held = null;
        }
        mouse(mx, my);
        long now = System.nanoTime();
        double passed = drawnAt == 0 ? 0 : (now - drawnAt) / 1e9;
        drawnAt = now;
        for (Figure figure : FIGURES.values()) {
            figure.doll.hurry = entering;
            figure.doll.wide = w / 2.0 / scale;
            figure.doll.high = floor / scale;
            figure.doll.move(passed, toX, toY);
        }
        Scene.View view = Scene.aim(scale, floor, w, h, mx);
        scale = (float) view.scale();
        floor = (int) Math.round(view.floor());
        boolean ground = Scene.shown();
        g.gradient(0, 0, w, h / 3, ground ? 0x40000000 : 0x70000000, 0);
        g.gradient(0, h / 2, w, h, 0, ground ? 0x40000000 : 0xB0000000);
        if (!ground) {
            stage(g, w / 2, floor, (int) (scale * Math.max(1.35, (FIGURES.size() / 2) * APART + 0.8)), theme);
        }
        List<Actor> actors = new ArrayList<>();
        float middle = (float) (view.floor() - h / 2.0) / scale; // the floor, seen from the middle of the screen
        for (Figure figure : FIGURES.values()) {
            Doll doll = figure.doll;
            if (entering && view.far() < NEAREST) {
                break; // the camera is in your head
            }
            int x = (int) (w / 2.0 + doll.x * scale);
            double high = Math.max(0, doll.y - Doll.MIDDLE);
            oval(g, x, floor, (int) (scale * Math.max(0.12, 0.38 - high * 0.12)), Math.max(2, (int) (scale * 0.07)), (int) Math.max(30, 110 - high * 50) << 24);
            dress(figure, toX, toY, now, turn);
            // On a big screen it would otherwise reach out of the space that a menu has for it, and be cut off
            float most = 400 / (scale * mc.getWindow().getGuiScale());
            float back = figure == held ? -Math.min(1.1f, most) : Math.min(figure.row * (float) BACK, most);
            actors.add(new Actor(figure.state, NAKED ? null : under(figure.under, figure.state), (float) doll.x, (float) doll.y - middle, back, (float) Doll.MIDDLE));
        }
        if (!actors.isEmpty()) {
            players(g, actors, scale, w, h);
        }
        if (Enter.slow()) {
            String line = "Your world is loading" + ".".repeat((int) (now / 400_000_000 % 4));
            whole.text(font, line, w / 2 - font.width("Your world is loading") / 2, h - 24, 0xFFFFFFFF, true);
            return;
        }
        if (g.seen() <= 0) {
            return;
        }
        for (Figure figure : FIGURES.values()) {
            if (figure.doll.loose()) {
                continue; // nobody can read it then
            }
            tag(g, font, theme, figure, (int) (w / 2.0 + figure.doll.x * scale), (int) (floor - (figure.doll.y + Doll.TALL / 2 + 0.16) * scale));
        }
        words(g, font, theme, w, floor);
        for (Place place : PLACES) {
            draw(g, font, theme, place, !entering && place.widget.active && place.widget.isMouseOver(seenX, seenY) && held == null);
        }
    }

    /** Only the players, for {@link PhotoScreen}. turn: how far around them the camera is, in degrees. lift: in halves of the screen. */
    static void photo(Canvas g, double turn, double zoom, double lift, boolean frozen) {
        Minecraft mc = Minecraft.getInstance();
        int w = g.width();
        int h = g.height();
        cast(mc);
        Scene.orbit = turn;
        Scene.still = true;
        float usual = scale(w, h);
        long now = System.nanoTime();
        double passed = drawnAt == 0 ? 0 : (now - drawnAt) / 1e9;
        drawnAt = now;
        double low = h / 2.0 + (floor(h) - h / 2.0) * zoom + lift * h / 2;
        Scene.View view = Scene.aim(usual * zoom, low, w, h, w / 2.0);
        float scale = (float) view.scale();
        float middle = (float) (view.floor() - h / 2.0) / scale;
        float most = 400 / (scale * mc.getWindow().getGuiScale());
        double angle = Math.toRadians(turn);
        if (!Scene.shown()) {
            stage(g, w / 2, (int) view.floor(), (int) (scale * Math.max(1.35, (FIGURES.size() / 2) * APART + 0.8)), Settings.theme);
        }
        List<Actor> actors = new ArrayList<>();
        for (Figure figure : FIGURES.values()) {
            Doll doll = figure.doll;
            if (!frozen || figure.posed == 0) {
                doll.hurry = false;
                doll.wide = w / 2.0 / usual;
                doll.high = floor(h) / usual;
                doll.move(passed, 0, 1.6);
                dress(figure, doll.x, doll.y + 0.7, now, 0);
                figure.posed = figure.state.bodyRot;
            }
            figure.state.bodyRot = (float) (figure.posed - turn);
            double back = figure.row * BACK;
            double x = doll.x * Math.cos(angle) - back * Math.sin(angle);
            double z = doll.x * Math.sin(angle) + back * Math.cos(angle);
            oval(g, (int) (w / 2.0 + x * scale), (int) view.floor(), (int) (scale * 0.38), Math.max(2, (int) (scale * 0.07)), 110 << 24);
            actors.add(new Actor(figure.state, under(figure.under, figure.state), (float) x, (float) doll.y - middle, Math.clamp((float) z, -most, most), (float) Doll.MIDDLE));
        }
        players(g, actors, scale, w, h);
    }

    private static void players(Canvas g, List<Actor> actors, float scale, int w, int h) {
        AvatarRenderState all = new AvatarRenderState();
        all.entityType = Compat.playerType();
        ((Emotes.Holder) all).piclient$cast(actors);
        try {
            g.players(all, scale, 0, 0, w, h);
        } catch (RuntimeException e) {
            failed(e);
        }
    }

    /** A round floor with a ring of light. */
    private static void stage(Canvas g, int x, int y, int wide, Theme theme) {
        int high = Math.max(6, wide / 7);
        int light = theme.accent() & 0xFFFFFF;
        oval(g, x, y, wide + 3, high + 2, 0x60000000 | light);
        oval(g, x, y, wide, high, 0xC0000000 | theme.panel() & 0xFFFFFF);
        oval(g, x, y, wide * 3 / 4, high * 3 / 4, 0x18000000 | light);
    }

    private static void oval(Canvas g, int x, int y, int wide, int high, int color) {
        for (int i = -high; i < high; i++) {
            double t = (i + 0.5) / high;
            int half = (int) Math.round(wide * Math.sqrt(1 - t * t));
            g.fill(x - half, y + i, x + half, y + i + 1, color);
        }
    }

    /** Someone who does nothing, without a world around them. */
    static AvatarRenderState standing(PlayerSkin skin, double now) {
        AvatarRenderState s = new AvatarRenderState();
        stand(s, skin, now);
        return s;
    }

    private static void stand(AvatarRenderState s, PlayerSkin skin, double now) {
        s.entityType = Compat.playerType();
        s.skin = skin;
        s.showHat = s.showJacket = s.showLeftSleeve = s.showRightSleeve = s.showLeftPants = s.showRightPants = true;
        s.showCape = skin.cape() != null;
        s.boundingBoxWidth = 0.6f;
        s.boundingBoxHeight = 1.8f;
        s.eyeHeight = 1.62f;
        s.scale = s.ageScale = s.speedValue = 1;
        s.ageInTicks = (float) (now % 50_000 * 20);
    }

    /** The body of this player, without anything that could be see-through. */
    static AvatarRenderState under(AvatarRenderState s, AvatarRenderState of) {
        stand(s, of.skin, 0);
        s.showHat = s.showJacket = s.showLeftSleeve = s.showRightSleeve = s.showLeftPants = s.showRightPants = s.showCape = false;
        s.id = of.id;
        s.ageInTicks = of.ageInTicks;
        s.walkAnimationPos = of.walkAnimationPos;
        s.walkAnimationSpeed = of.walkAnimationSpeed;
        s.bodyRot = of.bodyRot;
        s.yRot = of.yRot;
        s.xRot = of.xRot;
        ((Emotes.Holder) s).piclient$look(((Emotes.Holder) of).piclient$look());
        ((Emotes.Holder) s).piclient$solid(true);
        Emotes.Twin twin = new Emotes.Twin();
        if (UNLIKE) {
            return s;
        }
        ((Emotes.Holder) s).piclient$twin(twin);
        ((Emotes.Holder) of).piclient$twin(twin);
        return s;
    }

    private static List<Emote> favorites() {
        List<Emote> own = Settings.EMOTES.stream().filter(Emote.ALL::containsKey).map(Emote.ALL::get).toList();
        return own.isEmpty() ? USUAL.stream().map(Emote.ALL::get).toList() : own;
    }

    /** Puts everything the game wants to know about a player into its state. */
    private static void dress(Figure figure, double toX, double toY, long now, double turn) {
        AvatarRenderState s = figure.state;
        Doll doll = figure.doll;
        stand(s, figure.skin(), now / 1e9 + (figure.uuid.hashCode() & 63));
        s.id = figure.uuid.hashCode();
        s.walkAnimationPos = (float) doll.steps();
        s.walkAnimationSpeed = (float) doll.pace();
        // Everyone looks at the mouse, you a bit more than the others. Whoever is held looks at you
        boolean me = Emotes.isMe(figure.uuid);
        double much = doll.sees() * (me ? 1 : 0.55) * (1 - turn);
        double side = Math.atan((toX - doll.x) / 1.6) * much;
        double up = Math.atan((toY - doll.y - 0.7) / 1.6) * much;
        s.bodyRot = doll.limp() ? 180 : (float) (180 - doll.facing() * 65 - side * 18 + Math.toDegrees(doll.turned()) + 180 * turn);
        s.yRot = doll.limp() ? 0 : (float) (-side * 28 + doll.facing() * 30);
        s.xRot = (float) (-up * 24);
        Emotes.Holder holder = (Emotes.Holder) s;
        holder.piclient$look(doll.limp() ? new Emotes.Look(doll.pose(), 1) : Emotes.look(figure.uuid));
        holder.piclient$face(Feature.FACES.on() ? Faces.look(figure.uuid, s.skin, doll.held() ? 0.55 + 0.45 * Math.sin(now / 9e7) : Call.loud(figure.uuid)) : null);
    }

    private static final int SONG = 72; // as wide as the space between two players

    private static void tag(Canvas g, Font font, Theme theme, Figure figure, int x, int y) {
        Friends.Group group = Friends.state.group;
        boolean talks = Call.speaks(figure.id);
        boolean inVoice = group != null && group.voice.contains(figure.id);
        Call.Member member = Call.members().stream().filter(m -> m.id.equals(figure.id)).findFirst().orElse(null);
        String about = member != null && !(Emotes.isMe(figure.uuid) ? Call.mic : member.mic) ? "muted" : inVoice ? "in voice" : figure.status;
        String song = Friends.state.party.stream().filter(p -> p.id.equals(figure.id) && p.song != null)
                .map(p -> "\u266a " + p.song.title).findFirst().orElse("");
        song = font.width(song) > SONG ? font.plainSubstrByWidth(song, SONG - font.width("\u2026")).strip() + "\u2026" : song;
        int width = font.width(figure.name);
        int tall = 12 + (about.isEmpty() ? 0 : 9) + (song.isEmpty() ? 0 : 10);
        int top = y - tall;
        int half = Math.max(Math.max(width, font.width(about)), font.width(song)) / 2 + 5;
        g.fill(x - half, top, x + half, y, 0x90000000);
        if (talks) {
            g.fill(x - half, top, x + half, top + 1, theme.accent());
        }
        g.text(font, figure.name, x - width / 2, top + 2, talks ? theme.accent() : 0xFFFFFFFF, false);
        if (!about.isEmpty()) {
            g.text(font, about, x - font.width(about) / 2, top + 12, 0xFFB8B8B8, false);
        }
        if (!song.isEmpty()) {
            g.text(font, song, x - font.width(song) / 2, y - 10, theme.accent(), false);
        }
    }

    private static void words(Canvas g, Font font, Theme theme, int w, int floor) {
        g.push(EDGE, 8, 2);
        g.text(font, "Minecraft", 0, 0, 0xFFFFFFFF, true);
        g.pop();
        g.text(font, "Pi Client", EDGE + 1, 27, theme.accent(), true);
        if (modsAt > 0) {
            g.text(font, "Mods", EDGE + 1, modsAt, 0xFFB8B8B8, true);
        }
        String line = !PiClient.flash().isEmpty() ? PiClient.flash() : !Friends.notice().isEmpty() ? Friends.notice()
                : !Call.CALLERS.isEmpty() ? Call.CALLERS.values().iterator().next() + " is calling. Press " + MenuScreen.keyName(Settings.callKey) : "";
        if (!line.isEmpty()) {
            int half = font.width(line) / 2 + 6;
            g.fill(w / 2 - half, 30, w / 2 + half, 44, 0xB0000000);
            g.text(font, line, w / 2 - half + 6, 33, theme.accent(), false);
        }
        String hint = FIGURES.size() > 1 ? "" : !Feature.FRIENDS.on() ? "Turn on Friends to have your party here"
                : Friends.connected() ? "Invite friends to your party, and they stand here with you" : Friends.status;
        g.text(font, hint, w / 2 - font.width(hint) / 2, floor + 14, 0xFFB8B8B8, true);
    }

    private static void draw(Canvas g, Font font, Theme theme, Place place, boolean hover) {
        AbstractWidget b = place.widget;
        int x = b.getX();
        int y = b.getY();
        int r = x + b.getWidth();
        int bottom = y + b.getHeight();
        if (x < 0) {
            return;
        }
        String text = label(b);
        int color = !b.active ? 0xFF808080 : 0xFFFFFFFF;
        switch (place.look) {
            case BIGGEST, BIG -> {
                boolean first = place.look == Look.BIGGEST;
                int back = first ? theme.accent() : 0xE0000000 | theme.button() & 0xFFFFFF;
                g.fill(x, y, r, bottom, b.active ? back : 0xC0303030);
                g.gradient(x, y, r, bottom, hover ? 0x50FFFFFF : 0x20FFFFFF, hover ? 0x20FFFFFF : 0x20000000);
                if (!first) {
                    g.fill(x, y, x + 3, bottom, theme.accent());
                }
                String loud = text.toUpperCase(Locale.ROOT);
                int on = !b.active ? color : first ? Theme.onTop(theme.accent()) : theme.text();
                g.text(font, loud, x + (b.getWidth() - font.width(loud)) / 2, y + (b.getHeight() - 8) / 2, on, false);
            }
            case SMALL -> {
                g.fill(x, y, r, bottom, hover ? 0xC0000000 : 0x70000000);
                g.fill(x, y, x + (hover ? 3 : 1), bottom, theme.accent());
                g.text(font, font.plainSubstrByWidth(text, b.getWidth() - 10), x + 7, y + 4, color, false);
            }
            case CHIP -> {
                boolean lit = b == voice && Call.active() || b == mic && Call.active() && !Call.mic;
                g.fill(x, y, r, bottom, lit ? theme.selected() : hover ? theme.hover() : 0xB0000000 | theme.panel() & 0xFFFFFF);
                String label = font.plainSubstrByWidth(text, b.getWidth() - 4);
                g.text(font, label, x + (b.getWidth() - font.width(label)) / 2, y + 5, b.active ? theme.text() : 0xFF808080, false);
            }
        }
        if (b.isFocused()) {
            g.outline(x - 1, y - 1, b.getWidth() + 2, b.getHeight() + 2, 0xFFFFFFFF);
        }
    }

    // Mouse and keyboard

    private static Figure at(Screen screen, double mx, double my) {
        float scale = scale(screen.width, screen.height);
        double x = (mx - screen.width / 2.0) / scale;
        double y = (floor(screen.height) - my) / scale;
        Figure best = null;
        for (Figure figure : FIGURES.values()) { // you are the first, and in front
            if (figure.doll.has(x, y) && (best == null || figure.row < best.row)) {
                best = figure;
            }
        }
        return best;
    }

    public static boolean clicked(Screen screen, double mx, double my, int button) {
        if (Enter.on()) {
            return true; // nobody is picked up any more
        }
        for (GuiEventListener child : screen.children()) {
            if (child.isMouseOver(mx, my)) {
                return false;
            }
        }
        Figure figure = at(screen, mx, my);
        if (figure == null) {
            return false;
        }
        pressedAt = System.nanoTime();
        pressedX = lastX = (int) mx;
        pressedY = (int) my;
        farthest = 0;
        if (button == InputConstants.MOUSE_BUTTON_LEFT) {
            held = figure;
            float scale = scale(screen.width, screen.height);
            figure.doll.grab((mx - screen.width / 2.0) / scale, (floor(screen.height) - my) / scale);
            if (Emotes.isMe(figure.uuid)) {
                Emotes.stop(Minecraft.getInstance());
            }
        } else if (button == InputConstants.MOUSE_BUTTON_RIGHT) {
            turning = figure;
        }
        return true;
    }

    /** Every press and release, before anyone else can take it: also outside of the window, or over another mod's menu. */
    public static void pressed(int button, boolean down) {
        if (button == InputConstants.MOUSE_BUTTON_LEFT) {
            leftDown = down;
        } else if (button == InputConstants.MOUSE_BUTTON_RIGHT) {
            rightDown = down;
        }
    }

    /** In pixels of the window. */
    public static void moved(double x, double y) {
        realX = x;
        realY = y;
    }

    private static void mouse(int mx, int my) {
        if (held != null) {
            farthest = Math.max(farthest, Math.hypot(mx - pressedX, my - pressedY));
            if (!leftDown) {
                boolean click = farthest < 3 && System.nanoTime() - pressedAt < 250_000_000L;
                held.doll.drop();
                if (click) {
                    held.doll.poke();
                }
                if (TEST) {
                    LOG.info("Lobby: {} {}", click ? "poked" : "threw", held.name);
                }
                held = null;
            }
        }
        if (turning != null) {
            turning.doll.turn((mx - lastX) * 0.03);
            lastX = mx;
            if (!rightDown) {
                turning = null;
            }
        }
    }

    /** Returns true if the key press was used up. */
    static boolean key(Minecraft mc, int key, boolean repeat) {
        if (Enter.on()) {
            return true;
        }
        if (key == Settings.menuKey || key == Settings.emoteKey || key == Settings.callKey) {
            if (!repeat) {
                Compat.setScreen(mc, key == Settings.menuKey ? new MenuScreen() : key == Settings.emoteKey ? new EmoteScreen() : new CallScreen());
            }
            return true;
        }
        return !repeat && number(mc, key);
    }

    /** One of the number keys, for a favorite emote. */
    static boolean number(Minecraft mc, int key) {
        String name = Compat.key(key).getName();
        int number = name.matches("key\\.keyboard\\.[1-9]") ? Character.digit(name.charAt(name.length() - 1), 10) : 0;
        List<Emote> favorites = favorites();
        if (number > 0 && number <= favorites.size()) {
            dance(mc, favorites.get(number - 1));
            return true;
        }
        return false;
    }
}
