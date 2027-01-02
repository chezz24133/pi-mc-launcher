package dev.piclient;

import com.google.gson.annotations.SerializedName;
import java.net.URI;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import net.minecraft.client.Minecraft;
import net.minecraft.world.phys.Vec3;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * The screens, cameras and videos of the other players with Pi Client on the same Minecraft server, and what they get to know
 * of yours. Videos of friends start by themselves. Those of strangers don't: your computer would load an address they chose.
 */
final class Shared {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    private static final double START = 48; // blocks from a screen
    private static final double STOP = 64;
    private static final long PAUSE = 1_500_000_000L; // nanoseconds between two orders to the server
    private static final long OFF = 1_000; // milliseconds that nobody notices

    /** A place in a world, and what is there. */
    static final class Thing {
        @SerializedName("in")
        String dimension = "";
        double x;
        double y;
        double z;
        float yaw;
        float pitch;
        String shows = ""; // of a screen: "video", or the player in the call
        boolean live; // of a camera

        Props.Prop prop() {
            return new Props.Prop(dimension, new Vec3(x, y, z), yaw, pitch);
        }

        static Thing of(Props.Prop p) {
            Thing thing = new Thing();
            thing.dimension = p.dimension();
            thing.x = p.at().x;
            thing.y = p.at().y;
            thing.z = p.at().z;
            thing.yaw = p.yaw();
            thing.pitch = p.pitch();
            return thing;
        }

        private String key() {
            return dimension + x + "," + y + "," + z + "," + yaw + "," + pitch + shows + live;
        }
    }

    static final class Film {
        String url = "";
        long number; // another one for each time someone presses Play
        long at; // milliseconds, or -1 for live
    }

    static final class Player {
        String from = "";
        List<Thing> screens = List.of();
        Thing camera;
        Film video;
        long age; // milliseconds
        transient long came = System.nanoTime();

        /** How far the video is right now, in milliseconds, or -1 for live. */
        long now() {
            return video.at < 0 ? -1 : video.at + age + (System.nanoTime() - came) / 1_000_000;
        }
    }

    private static final Map<String, Player> PLAYERS = new LinkedHashMap<>();
    private static final Map<String, Long> LEFT = new HashMap<>(); // videos you stopped, or that ended, by player
    private static final Map<String, Long> WANTED = new HashMap<>(); // videos of strangers you chose to watch
    private static String told = "";
    private static long toldAt; // when
    private static long toldTime = -1; // how far your video was then
    private static String mentioned = "";
    private static boolean something; // the server knows of something

    private Shared() {}

    static Iterable<Player> players() {
        return PLAYERS.values();
    }

    static void here(Set<String> ids) {
        PLAYERS.keySet().retainAll(new HashSet<>(ids));
    }

    static void got(Player p) {
        if (TEST) {
            LOG.info("Screens of {}: {}, camera {}, video {}", p.from, p.screens.size(), p.camera != null, p.video == null ? "none" : p.video.at);
        }
        PLAYERS.put(p.from, p);
    }

    /** After connecting or losing the connection. */
    static void forget() {
        PLAYERS.clear();
        told = "";
        something = false;
    }

    static String name(String id) {
        List<Friends.Person> known = new ArrayList<>(Friends.state.friends);
        known.addAll(Friends.state.party);
        return known.stream().filter(p -> p.id.equals(id)).map(p -> p.name).findFirst()
                .or(() -> Call.members().stream().filter(m -> m.id.equals(id)).map(m -> m.name).findFirst())
                .orElseGet(() -> nameHere(id));
    }

    private static String nameHere(String id) {
        Minecraft mc = Minecraft.getInstance();
        return mc.getConnection() == null ? "Someone" : mc.getConnection().getOnlinePlayers().stream()
                .filter(i -> i.getProfile().id().toString().replace("-", "").equals(id)).map(i -> i.getProfile().name()).findFirst().orElse("Someone");
    }

    private static boolean trusted(String id) {
        return Friends.state.friends.stream().anyMatch(p -> p.id.equals(id)) || Friends.state.party.stream().anyMatch(p -> p.id.equals(id))
                || Call.members().stream().anyMatch(m -> m.id.equals(id));
    }

    private static final List<String> KNOWN = List.of("youtube.com", "youtu.be", "twitch.tv", "vimeo.com", "soundcloud.com");
    private static final Set<String> ALLOWED = new HashSet<>(); // sites you said yes to, until the game ends

    /** The site of this address, or nothing if it is a strange one. */
    static String site(String address) {
        try {
            URI uri = URI.create(address);
            return uri.getHost() == null || uri.getRawUserInfo() != null ? "" : uri.getHost().toLowerCase(Locale.ROOT);
        } catch (IllegalArgumentException e) {
            return "";
        }
    }

    /** Anyone could have made the site to learn where you are, also if a friend shows it. */
    static boolean strange(String address) {
        String site = site(address);
        return Feature.ASK_LINKS.on() && !ALLOWED.contains(site) && KNOWN.stream().noneMatch(k -> site.equals(k) || site.endsWith("." + k));
    }

    /** It may start without a question. */
    private static boolean starts(Player p) {
        return chosen(WANTED, p) || trusted(p.from) && !strange(p.video.url);
    }

    private static boolean chosen(Map<String, Long> map, Player p) {
        Long number = map.get(p.from);
        return number != null && number == p.video.number;
    }

    /** From your eyes to the closest screen of this player that shows a video. */
    static double distance(Minecraft mc, String player) {
        Player p = PLAYERS.get(player);
        double closest = Double.MAX_VALUE;
        if (p != null && p.video != null && mc.level != null) {
            Vec3 eye = Compat.camera(mc).position();
            for (Thing s : p.screens) {
                if (s.shows.equals("video") && s.dimension.equals(Props.dimension(mc))) {
                    closest = Math.min(closest, eye.distanceTo(new Vec3(s.x, s.y, s.z)));
                }
            }
        }
        return closest;
    }

    private static Player closest(Minecraft mc, boolean mayStart) {
        Player best = null;
        double closest = START;
        for (Player p : PLAYERS.values()) {
            double far = distance(mc, p.from);
            if (far < closest && (!chosen(LEFT, p) && starts(p)) == mayStart) {
                closest = far;
                best = p;
            }
        }
        return best;
    }

    /** A video near you that waits for you to say yes. */
    static Player offer(Minecraft mc) {
        return Video.on() || !Feature.SCREENS.on() ? null : closest(mc, false);
    }

    static void accept(Player p) {
        LEFT.remove(p.from);
        WANTED.put(p.from, p.video.number);
        if (!site(p.video.url).isEmpty()) {
            ALLOWED.add(site(p.video.url));
        }
        watch(p);
    }

    /** You don't want to see it any more, or it is over. */
    static void leave(String player, long number) {
        LEFT.put(player, number);
    }

    private static void watch(Player p) {
        Video.watch(p.video.url, p.now(), p.from, p.video.number);
    }

    static void tick(Minecraft mc) {
        if (!Feature.SCREENS.on()) {
            PLAYERS.clear();
        }
        tell(mc);
        if (mc.player == null) {
            return;
        }
        String owner = Video.owner();
        if (Video.on() && owner.isEmpty()) {
            return; // your own one goes first
        }
        if (Video.on()) {
            Player p = PLAYERS.get(owner);
            if (p == null || p.video == null || p.video.number != Video.number() || distance(mc, owner) > STOP) {
                Video.stop();
            } else {
                Video.keepUp(p.now());
            }
            return;
        }
        Player next = Video.possible() ? closest(mc, true) : null;
        if (next != null) {
            watch(next);
            return;
        }
        Player offer = offer(mc);
        String mention = offer == null ? "" : offer.from + offer.video.number;
        if (offer != null && !mention.equals(mentioned) && !chosen(LEFT, offer)) {
            PiClient.flash(name(offer.from) + " shows a video here" + (strange(offer.video.url) ? " from " + (site(offer.video.url).isEmpty() ? "an unknown site" : site(offer.video.url))
                    + ", which would see your internet address" : "") + ". Press " + Compat.key(Settings.callKey).getDisplayName().getString() + ", then Watch", 6);
        }
        mentioned = mention;
    }

    /** What the others on this Minecraft server get to know. */
    private static void tell(Minecraft mc) {
        boolean share = Feature.SCREENS.on() && Feature.PEERS.on() && mc.level != null;
        List<Thing> screens = new ArrayList<>();
        Thing camera = null;
        Film video = null;
        if (share) {
            for (int i = 0; i < Props.screens(); i++) {
                Thing thing = Thing.of(Props.screen(i));
                thing.shows = Call.contentForScreen(i);
                screens.add(thing);
            }
            if (Props.camera() != null) {
                camera = Thing.of(Props.camera());
                camera.live = Call.active() && Call.show == Call.Show.WORLD;
            }
            if (Video.visible() && Video.owner().isEmpty() && Video.timeKnown()) {
                video = new Film();
                video.url = Video.address();
                video.number = Video.number();
                video.at = Video.time();
            }
        }
        StringBuilder key = new StringBuilder();
        screens.forEach(s -> key.append(s.key()).append(';'));
        key.append(camera == null ? "" : camera.key()).append(video == null ? "" : video.url + video.number + (video.at < 0));
        long now = System.nanoTime();
        boolean moved = video != null && video.at >= 0 && Math.abs(toldTime + (now - toldAt) / 1_000_000 - video.at) > OFF;
        boolean empty = key.isEmpty();
        if (!Friends.connected() || now - toldAt < PAUSE || !moved && key.toString().equals(told) || empty && !something) {
            return;
        }
        told = key.toString();
        toldAt = now;
        toldTime = video == null ? -1 : video.at;
        something = !empty;
        Friends.send("props", "screens", screens, "camera", camera, "video", video);
    }
}
