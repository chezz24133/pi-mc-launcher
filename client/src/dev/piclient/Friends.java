package dev.piclient;

import com.google.gson.Gson;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.annotations.SerializedName;
import com.mojang.authlib.exceptions.AuthenticationException;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;
import net.minecraft.SharedConstants;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.ConnectScreen;
import net.minecraft.client.gui.screens.DisconnectedScreen;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.client.gui.screens.multiplayer.JoinMultiplayerScreen;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.client.multiplayer.resolver.ServerAddress;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.network.chat.Component;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.util.HttpUtil;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Friends, chat, parties and hosted worlds, through server/friends_server.py. Everything here belongs to the game's main
 * thread, except the loop that keeps the connection.
 */
public final class Friends {
    static final String SERVER = System.getProperty("piclient.friends", "wss://friends.chezz.net");
    static final String PARTY = "party";
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final Gson GSON = new Gson();
    private static final int LONGEST_CHAT = 200; // lines kept for each chat

    static final class Person {
        String id = "";
        String name = "";
        String status = "";
        String face = "";
        Song song; // what this one in your party listens to, or null

        boolean online() {
            return !status.equals("offline");
        }
    }

    static final class Song {
        String title = "";
        String artist = "";
    }

    public static final class World {
        public String host = "";
        String name = "";
        String title = "";
        String version = "";
        int players;
        int most;
        boolean friend;
        @SerializedName("public")
        boolean open;
        transient boolean home; // found in the home network

        public String about() {
            return (home ? "At home: " : "") + name + ", " + players + "/" + most + " players" + (open ? friend ? ", public" : ", public world" : "");
        }

        public String title() {
            return title;
        }

        boolean fits() {
            return version.equals(version());
        }
    }

    /** Your party. */
    static final class Group {
        String code = "";
        @SerializedName("public")
        boolean open;
        int most;
        List<String> voice = List.of(); // who is in the voice chat
    }

    /** A public party of others. */
    static final class Party {
        String code = "";
        String name = "";
        int members;
        int most;
    }

    /** Where the leader of your party is. */
    static final class Goal {
        String name = "";
        String address = "";
        String host = ""; // of a world in Friends, instead of an address
        String version = "";

        String where() {
            if (host.isEmpty()) {
                return address;
            }
            String owner = state.worlds.stream().filter(w -> w.host.equals(host)).map(w -> w.name).findFirst().orElse(name);
            return owner + "'s world";
        }
    }

    static final class State {
        Group group;
        List<Party> parties = List.of();
        List<Person> friends = List.of();
        List<Person> requests = List.of();
        List<Person> sent = List.of();
        List<Person> blocked = List.of();
        List<Person> party = List.of();
        List<Person> invites = List.of();
        List<World> worlds = List.of();
        String face = "";
    }

    /** gift: what a click on it opens, or null. */
    record Line(String from, String text, Gifts.Gift gift) {}

    static String worldLink = ""; // whoever has it can join your world
    static State state = new State();
    static String me = "";
    static final Map<String, List<Line>> CHATS = new HashMap<>();
    static final Set<String> UNREAD = new HashSet<>();
    static volatile String status = "";
    static String notice = "";
    private static long noticeUntil;
    static boolean hosting;
    static boolean open; // the hosted world is public

    static boolean emotes; // this server passes on emotes that players added
    private static volatile Wire wire; // only while signed in
    private static Thread keeper;
    private static String goTo = System.getProperty("piclient.join", "");
    private static String told = "";
    private static boolean adopt;
    private static String toldPlace = ""; // to the party
    private static Goal goal; // not asked about yet
    private static String visited = ""; // whose world, and through which door
    private static String door = "";
    private static World asked; // about its mods, before joining it
    private static long askedAt;

    private Friends() {}

    static String version() {
        return SharedConstants.getCurrentVersion().name();
    }

    static boolean connected() {
        return wire != null;
    }

    // The connection

    private static void keepConnected() throws InterruptedException {
        int pause = 5;
        while (true) {
            if (!Feature.FRIENDS.on()) {
                status = "";
                Thread.sleep(200);
                continue;
            }
            long start = System.nanoTime();
            try {
                status = "Connecting…";
                talk();
            } catch (AuthenticationException e) {
                status = "Friends needs a Microsoft account";
                pause = 60;
            } catch (IOException | RuntimeException e) {
                status = e.getMessage() == null ? "Connection lost" : e.getMessage();
                LOG.info("Friends: {}", status);
            }
            pause = System.nanoTime() - start > 60_000_000_000L ? 5 : pause;
            for (int i = 0; i < pause * 5 && Feature.FRIENDS.on(); i++) {
                Thread.sleep(200);
            }
            pause = Math.min(60, pause * 2);
        }
    }

    private static void talk() throws IOException, InterruptedException, AuthenticationException {
        Minecraft mc = Minecraft.getInstance();
        try (Wire line = Wire.open(SERVER + "/ws")) {
            line.send(order("hello", "name", mc.getUser().getName(), "kind", "game"));
            String proof = JsonParser.parseString((String) line.receive()).getAsJsonObject().get("id").getAsString();
            if (!proof.matches("pimc-[0-9a-f]{32}")) {
                throw new IOException("The friends server asked for something strange"); // it could be the login of another server
            }
            Compat.proveLogin(mc, proof);
            line.send(order("proved"));
            while (Feature.FRIENDS.on()) {
                if (line.receive() instanceof String text) {
                    JsonObject message = Keys.hear(JsonParser.parseString(text).getAsJsonObject(), (kind, more) -> line.send(order(kind, more)),
                            who -> mc.execute(() -> newDevice(who)));
                    if (message == null) {
                        continue;
                    }
                    if (message.get("t").getAsString().equals("welcome")) {
                        wire = line;
                    }
                    mc.execute(() -> handle(mc, message));
                }
            }
        } finally {
            wire = null;
            mc.execute(() -> {
                state = new State();
                told = "";
                toldPlace = "";
                goal = null;
                emotes = false;
                Pings.forget();
                Queue.possible = false;
                Clips.server(null);
                worldLink = "";
                Music.forget();
                Added.forget();
                Emotes.forget();
                Shared.forget();
                Call.over();
                Tunnel.refused();
            });
        }
    }

    private static String order(String kind, Object... more) {
        JsonObject order = new JsonObject();
        order.addProperty("t", kind);
        for (int i = 0; i < more.length; i += 2) {
            order.add((String) more[i], GSON.toJsonTree(more[i + 1]));
        }
        return order.toString();
    }

    static void send(String kind, Object... more) {
        Wire now = wire;
        if (now != null) {
            now.send(order(kind, more));
        }
    }

    static void visit(String host, String ref) {
        send("visit", "id", host, "ref", ref);
    }

    static void turnOff() {
        Feature.FRIENDS.set(false);
        if (!Home.on()) {
            stopHosting(Minecraft.getInstance());
        }
        Wire now = wire;
        if (now != null) {
            now.close();
        }
    }

    private static void handle(Minecraft mc, JsonObject message) {
        try {
            switch (message.get("t").getAsString()) {
                case "welcome" -> {
                    me = text(message, "id");
                    emotes = message.has("emotes");
                    Pings.possible = message.has("pings");
                    Gifts.possible = message.has("gifts");
                    Queue.possible = message.has("songs");
                    Clips.server(message.has("clips") ? text(message, "clips") : null);
                    adopt = Settings.face.isEmpty();
                    if (!adopt) {
                        send("face", "face", Settings.face);
                    }
                }
                case "state" -> {
                    state = GSON.fromJson(message, State.class);
                    if (adopt && Face.read(state.face) != null) { // made in another profile
                        Settings.face = state.face;
                    }
                    adopt = false;
                    Emotes.forgetStrangers();
                    status = "Online";
                }
                case "say" -> said(mc, message);
                case "note" -> notice(text(message, "text"));
                case "error" -> {
                    Tunnel.refused();
                    notice(text(message, "text"));
                }
                case "here" -> {
                    Set<String> ids = message.getAsJsonArray("ids").asList().stream().map(JsonElement::getAsString).collect(Collectors.toSet());
                    Emotes.here(ids.stream().map(Friends::uuid).collect(Collectors.toSet()));
                    Shared.here(ids);
                }
                case "props" -> Shared.got(GSON.fromJson(message, Shared.Player.class));
                case "emote" -> {
                    UUID who = uuid(text(message, "from"));
                    if (!Emotes.isAtHome(who)) { // that way is shorter
                        Emotes.shown(who, text(message, "id"), message.get("age").getAsLong());
                    }
                }
                case "emote_want" -> Added.give(text(message, "id"), text(message, "ticket"));
                case "emote_file" -> Added.take(mc, text(message, "id"), text(message, "ticket"));
                case "queue" -> Queue.asked(text(message, "from"), text(message, "name"), text(message, "title"), text(message, "artist"));
                case "ping" -> Pings.got(mc, message);
                case "gift" -> shared(mc, message);
                case "shared_link" -> Clips.linked(mc, text(message, "name"), text(message, "id"), message.get("party").getAsBoolean());
                case "hosted" -> {
                    worldLink = text(message, "link").matches("https?://[A-Za-z0-9.:/_-]{1,160}") ? text(message, "link") : "";
                    if (Boolean.getBoolean("piclient.test")) {
                        LOG.info("Friends: world link {}", worldLink);
                    }
                }
                case "gift_want" -> Gifts.give(message.get("size").getAsInt(), text(message, "ticket"));
                case "gift_file" -> Gifts.take(mc, text(message, "id"), text(message, "ticket"));
                case "ring" -> Call.ring(mc, text(message, "from"), text(message, "name"));
                case "ringless" -> Call.ringless(text(message, "from"));
                case "media" -> Call.begin(text(message, "ticket"));
                case "call" -> Call.update(message);
                case "mods" -> {
                    if (asked != null && asked.host.equals(text(message, "id"))) {
                        World world = asked;
                        asked = null;
                        JsonElement mods = message.get("mods");
                        List<String> missing = mods.isJsonNull() ? List.of()
                                : GameMods.missing(List.of(GSON.fromJson(mods, GameMods.Mod[].class)));
                        if (missing.isEmpty()) {
                            connect(mc, world);
                        } else {
                            LOG.info("Friends: that world needs {}", String.join(", ", missing));
                            Compat.setScreen(mc, new MissingModsScreen(world.name + "'s world needs mods you don't have", missing,
                                    "It will probably not let you in", () -> connect(mc, world), null, List.of("--join", world.host)));
                        }
                    }
                }
                case "follow" -> {
                    goal = GSON.fromJson(message, Goal.class);
                    LOG.info("Friends: the party goes to {}", goal.host.isEmpty() ? "a server" : "a world");
                }
                case "go" -> goTo = text(message, "id");
                case "tunnel" -> {
                    IntegratedServer server = mc.getSingleplayerServer();
                    if (text(message, "side").equals("guest")) {
                        Tunnel.guest(text(message, "ticket"), text(message, "id"));
                    } else if (hosting && server != null && server.isPublished()) {
                        Tunnel.host(text(message, "ticket"), server.getPort());
                    }
                }
                default -> { }
            }
        } catch (RuntimeException e) {
            LOG.warn("Friends: could not read a message", e);
        }
    }

    static String text(UUID id) {
        return id.toString().replace("-", "");
    }

    static boolean inParty(UUID id) {
        String text = text(id);
        return state.party.stream().anyMatch(p -> p.id.equals(text));
    }

    /** The face this player made, or nothing. */
    static String face(UUID id) {
        Call.Member member = Call.member(id);
        String text = text(id);
        return member != null ? member.face : state.party.stream().filter(p -> p.id.equals(text)).map(p -> p.face).findFirst().orElse("");
    }

    static UUID uuid(String id) {
        return UUID.fromString(id.replaceFirst("(.{8})(.{4})(.{4})(.{4})(.{12})", "$1-$2-$3-$4-$5"));
    }

    private static String text(JsonObject message, String key) {
        return message.get(key).getAsString();
    }

    private static void said(Minecraft mc, JsonObject message) {
        String from = text(message, "from");
        boolean mine = from.equals(me);
        boolean party = text(message, "to").equals(PARTY);
        String chat = party ? PARTY : mine ? text(message, "to") : from;
        List<Line> lines = CHATS.computeIfAbsent(chat, c -> new ArrayList<>());
        boolean odd = message.has("odd") && message.get("odd").getAsBoolean(); // this friend's messages are encrypted otherwise
        String text = text(message, "text") + (odd ? " (not encrypted)" : "");
        lines.add(new Line(mine ? "You" : text(message, "name"), text, null));
        trim(lines);
        if (Boolean.getBoolean("piclient.test")) {
            LOG.info("Friends: {} message of {}: {}", message.has("safe") ? "encrypted" : "plain", from, text);
        }
        if (mine || FriendsScreen.showsChat(mc, chat)) {
            return;
        }
        UNREAD.add(chat);
        String line = (party ? "[Party] " : "[Friends] ") + text(message, "name") + ": " + text;
        if (mc.player != null) {
            Compat.showMessage(mc, Component.literal(line));
        }
    }

    /** Whoever got into an account could read along with a device of their own. */
    private static void newDevice(String who) {
        String name = state.friends.stream().filter(p -> p.id.equals(who)).map(p -> p.name).findFirst().orElse("Someone in your party");
        String text = who.equals(me) ? "A new device of yours can read your messages now. If that wasn't you, unlink Discord in the launcher"
                : name + " has a new device. Compare your codes if you want to be sure";
        if (!who.equals(me) && state.friends.stream().anyMatch(p -> p.id.equals(who))) {
            tell(who, text);
        }
        notice(text);
    }

    /** A line in a chat that only you see. */
    static void tell(String chat, String text) {
        List<Line> lines = CHATS.computeIfAbsent(chat, c -> new ArrayList<>());
        lines.add(new Line("", text, null));
        trim(lines);
    }

    private static void trim(List<Line> lines) {
        if (lines.size() > LONGEST_CHAT) {
            lines.removeFirst();
        }
    }

    private static void shared(Minecraft mc, JsonObject message) {
        Gifts.Gift gift = Gifts.read(message);
        boolean mine = text(message, "from").equals(me);
        LOG.info("Friends: {} shared a {}", mine ? "you" : gift.owner(), gift.what());
        List<Line> lines = CHATS.computeIfAbsent(PARTY, c -> new ArrayList<>());
        lines.add(new Line(mine ? "You" : gift.owner(), "shared " + gift.title(), gift));
        trim(lines);
        if (mine) {
            notice("Your party can see it now");
        } else if (!FriendsScreen.showsChat(mc, PARTY)) {
            UNREAD.add(PARTY);
            notice(gift.owner() + " shared " + gift.title() + ". It is in the party chat");
        }
    }

    static void notice(String text) {
        notice = text;
        noticeUntil = System.nanoTime() + 5_000_000_000L;
        PiClient.flash(text, 4);
    }

    static String notice() {
        return System.nanoTime() - noticeUntil < 0 ? notice : "";
    }

    /** How many things wait for an answer. */
    public static int waiting() {
        return state.requests.size() + state.invites.size() + UNREAD.size() + Call.CALLERS.size();
    }

    // Worlds

    static void tick(Minecraft mc) {
        if (Feature.FRIENDS.on() && keeper == null) {
            keeper = new Thread(() -> {
                try {
                    keepConnected();
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                } catch (LinkageError e) {
                    status = "Your Java is missing a part that Friends needs";
                    LOG.warn("Friends can't run with this Java", e);
                }
            }, "Pi Client friends");
            keeper.setDaemon(true);
            keeper.start();
        }
        if (!Feature.FRIENDS.on() && connected()) { // switched off in the menu or with a key
            turnOff();
        }
        IntegratedServer server = mc.getSingleplayerServer();
        if (hosting && (server == null || !server.isPublished() || !Feature.FRIENDS.on() && !Home.on())) {
            stopHosting(mc);
        }
        Wire now = wire;
        if (hosting && now != null) {
            String title = server.getWorldData().getLevelName();
            String order = order("host", "title", title, "version", version(), "players", server.getPlayerCount(),
                    "most", server.getMaxPlayers(), "public", open);
            if (!order.equals(told)) {
                boolean fresh = told.isEmpty();
                told = order;
                now.send(order);
                if (fresh) {
                    Thread.ofVirtual().start(GameMods::tell);
                }
            }
        }
        tellPlace(mc);
        if (goal != null && canLeave(mc)) {
            Goal to = goal;
            goal = null;
            follow(mc, to);
        }
        if (asked != null && System.nanoTime() - askedAt > 3_000_000_000L) { // an older server doesn't answer
            World world = asked;
            asked = null;
            connect(mc, world);
        }
        if (!goTo.isEmpty() && canLeave(mc) && status.equals("Online")) {
            String host = goTo;
            goTo = "";
            state.worlds.stream().filter(w -> w.host.equals(host)).findFirst()
                    .ifPresentOrElse(w -> join(mc, w), () -> notice("That world is not open any more"));
        }
    }

    static boolean leads() {
        return !state.party.isEmpty() && state.party.getFirst().id.equals(me);
    }

    /** The host of the world in Friends that you are in, or nothing. */
    private static String visiting(Minecraft mc) {
        ServerData server = mc.player == null ? null : mc.getCurrentServer();
        return hosting && mc.player != null ? me : server != null && server.ip.equals(door) ? visited : "";
    }

    private static String address(Minecraft mc) {
        ServerData server = mc.player == null || mc.getSingleplayerServer() != null ? null : mc.getCurrentServer();
        return server == null || server.isRealm() || server.ip.equals(door) ? "" : server.ip;
    }

    private static void tellPlace(Minecraft mc) {
        if (!connected() || !leads()) {
            toldPlace = "";
            return;
        }
        String host = visiting(mc);
        String place = state.group == null ? "" : state.group.open + " " + address(mc) + " " + host;
        boolean nowhere = place.isBlank() || host.isEmpty() && address(mc).isEmpty();
        // your own world has to be known to the server first
        if (place.equals(toldPlace) || nowhere && toldPlace.isEmpty() || hosting && state.worlds.stream().noneMatch(w -> w.host.equals(me))) {
            return;
        }
        toldPlace = nowhere ? "" : place;
        send("at", "address", address(mc), "host", host, "version", version());
    }

    private static void follow(Minecraft mc, Goal to) {
        if (to.host.isEmpty() ? to.address.equalsIgnoreCase(address(mc)) : to.host.equals(visiting(mc))) {
            return;
        }
        if (!to.version.isEmpty() && !to.version.equals(version())) {
            notice(to.name + " went to " + to.where() + " with Minecraft " + to.version);
        } else if (!Feature.FOLLOW.on()) {
            notice(to.name + " went to " + to.where());
        } else {
            Screen open = Compat.screen(mc);
            Screen back = open instanceof DisconnectedScreen || open instanceof FollowScreen ? mc.player == null ? new TitleScreen() : null : open;
            Compat.setScreen(mc, new FollowScreen(to, back, hosting && !guests(mc).isEmpty()));
        }
    }

    static void go(Minecraft mc, Goal to) {
        if (!to.host.isEmpty()) {
            goTo = to.host;
        } else if (ServerAddress.isValidAddress(to.address)) {
            ServerData data = new ServerData(to.name + "'s party", to.address, ServerData.Type.OTHER);
            ConnectScreen.startConnecting(new TitleScreen(), mc, ServerAddress.parseString(to.address), data, false, null);
        }
    }

    /** Not while a world is loading, saving or being connected to. */
    private static boolean canLeave(Minecraft mc) {
        Screen screen = Compat.screen(mc);
        return !Enter.on() && (mc.player != null || !Compat.loading(mc) && (screen instanceof TitleScreen || screen instanceof FriendsScreen || screen instanceof FollowScreen
                || screen instanceof DisconnectedScreen || screen instanceof JoinMultiplayerScreen));
    }

    /** Those of others, from the friends server and the home network. */
    static List<World> worlds() {
        List<World> all = new ArrayList<>(state.worlds);
        for (World w : Home.worlds()) {
            if (!known(w.host)) {
                all.add(w);
            }
        }
        all.removeIf(w -> w.host.equals(me));
        return all;
    }

    private static boolean known(String host) {
        return connected() && state.worlds.stream().anyMatch(w -> w.host.equals(host));
    }

    /** Worlds you can join with this version of the game, those of friends first. */
    public static List<World> joinable() {
        return worlds().stream().filter(World::fits).sorted(Comparator.comparing(w -> !w.friend)).toList();
    }

    public static void join(Minecraft mc, World world) {
        if (world.host.equals(me)) {
            return;
        }
        if (!world.fits()) {
            notice("That world needs Minecraft " + world.version);
            return;
        }
        if (!known(world.host)) {
            connect(mc, world);
            return;
        }
        asked = world;
        askedAt = System.nanoTime();
        send("wants", "id", world.host);
    }

    /** Straight through the home network if that works, otherwise through the friends server. */
    static void connect(Minecraft mc, World world) {
        InetSocketAddress home = Home.door(world.host);
        if (home == null) {
            if (known(world.host)) {
                relay(mc, world);
            } else {
                notice("That world is not open any more");
            }
            return;
        }
        Tunnel.start("home door", () -> {
            boolean open = Home.reaches(home);
            mc.execute(() -> {
                if (open) {
                    door = home.getAddress().getHostAddress() + ":" + home.getPort();
                    visited = known(world.host) ? world.host : "";
                    LOG.info("Friends: joining through the home network");
                    // as a LAN world, so that it also works while the login servers can't be reached
                    ServerData data = new ServerData(world.name + "'s world", door, ServerData.Type.LAN);
                    ConnectScreen.startConnecting(new TitleScreen(), mc, ServerAddress.parseString(door), data, false, null);
                } else if (known(world.host)) {
                    relay(mc, world);
                } else {
                    notice("A firewall on " + world.name + "'s computer is in the way");
                }
            });
        });
    }

    private static void relay(Minecraft mc, World world) {
        try {
            String address = "127.0.0.1:" + Tunnel.openDoor(world.host);
            ServerMods.friend(address);
            door = address;
            visited = world.host;
            ServerData data = new ServerData(world.name + "'s world", address, ServerData.Type.OTHER);
            ConnectScreen.startConnecting(new TitleScreen(), mc, ServerAddress.parseString(address), data, false, null);
        } catch (IOException e) {
            notice("Could not open a port on this computer");
        }
    }

    static void host(Minecraft mc) {
        IntegratedServer server = mc.getSingleplayerServer();
        if (server == null || !server.isPublished() && !Compat.publish(server, HttpUtil.getAvailablePort())) {
            notice("This world could not be opened");
            return;
        }
        LOG.info("Friends: this world is open on port {}", server.getPort());
        open = false;
        hosting = true;
        Guests.begin();
        told = "";
    }

    static void stopHosting(Minecraft mc) {
        if (!hosting) {
            return;
        }
        hosting = false;
        open = false;
        send("unhost");
        IntegratedServer server = mc.getSingleplayerServer();
        if (server != null) {
            guests(mc).forEach(guest -> kick(mc, guest));
            Compat.unpublish(server);
            LOG.info("Friends: this world is closed again, published: {}", server.isPublished());
        }
        Guests.over();
    }

    static List<Person> guests(Minecraft mc) {
        List<Person> guests = new ArrayList<>();
        IntegratedServer server = mc.getSingleplayerServer();
        if (server != null) {
            for (ServerPlayer player : List.copyOf(server.getPlayerList().getPlayers())) {
                if (!player.getUUID().equals(mc.getUser().getProfileId())) {
                    Person guest = new Person();
                    guest.id = player.getUUID().toString().replace("-", "");
                    guest.name = player.getGameProfile().name();
                    guests.add(guest);
                }
            }
        }
        return guests;
    }

    static void kick(Minecraft mc, Person guest) {
        IntegratedServer server = mc.getSingleplayerServer();
        UUID id = uuid(guest.id);
        if (server != null) {
            server.execute(() -> {
                ServerPlayer player = server.getPlayerList().getPlayer(id);
                if (player != null) {
                    player.connection.disconnect(Component.literal("The host asked you to leave"));
                }
            });
        }
    }
}
