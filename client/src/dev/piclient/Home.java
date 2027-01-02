package dev.piclient;

import com.google.gson.Gson;
import com.google.gson.JsonSyntaxException;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.MulticastSocket;
import java.net.NetworkInterface;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.Semaphore;
import net.minecraft.client.Minecraft;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.core.UUIDUtil;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Games on the same home network find each other without the friends server, also without internet: their worlds, emotes
 * and ragdolls. Each tells all of its own state every two seconds and whenever it changes, so a lost packet does no harm.
 * Nobody proves who they are here, as in Minecraft's own LAN worlds. Nothing that matters may depend on it.
 */
final class Home {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final Gson GSON = new Gson();
    private static final String GROUP = "239.255.80.67"; // stays in the home network
    private static final int PORT = 47867;
    private static final int MOST_PEERS = 32;
    private static final int LARGEST = 1400; // bytes of a packet
    private static final int EVERY = 2000; // milliseconds
    private static final long GONE = 9_000_000_000L; // nanoseconds
    private static final int PATIENCE = 10_000; // milliseconds
    private static final String SELF = UUID.randomUUID().toString();
    private static final Map<String, Peer> PEERS = new ConcurrentHashMap<>();
    private static final Set<String> DANCED = ConcurrentHashMap.newKeySet(); // what others may ask for
    private static final Map<String, Integer> SHOWN = new HashMap<>(); // the last turn of each that was shown

    private static volatile Net net;
    private static volatile Me mine;
    private static long triedAt;
    private static String emote = "";
    private static int turn;
    private static long since;
    private static Map<UUID, Peer> here = Map.of();

    /** What a packet says. Everything can be missing or wrong. */
    private static final class Packet {
        int pimc;
        String from;
        String id;
        String name;
        String version;
        int files;
        String emote;
        int turn;
        long age;
        Open world;
        boolean bye;

        boolean fine() {
            return pimc == 1 && from != null && from.matches("[0-9a-f-]{36}") && id != null && id.matches("[0-9a-f]{32}")
                    && name != null && name.matches("\\w{1,16}") && version != null && version.matches("[\\w.+ -]{1,32}") && files >= 0 && files < 65536
                    && emote != null && emote.matches("[\\w:.-]{0,80}") && age >= 0 && (world == null || world.fine());
        }
    }

    private static final class Open {
        String title;
        int port;
        int players;
        int most;

        boolean fine() {
            return title != null && title.length() <= 64 && title.chars().noneMatch(c -> c < ' ' || c == '\u00a7') && port > 0 && port < 65536
                    && players >= 0 && players < 1000 && most >= 0 && most < 1000;
        }
    }

    private record Peer(Packet says, InetAddress at, int port, long seen) {}

    /** What this game tells. `since` is when the emote began. */
    private record Me(String id, String name, String version, String emote, int turn, long since, String title, int port, int players, int most) {}

    private Home() {}

    static boolean on() {
        return Feature.HOME.on();
    }

    /** Main thread. */
    static void tick(Minecraft mc) {
        Net now = net;
        if (!on()) {
            if (now != null) {
                net = null;
                mine = null;
                now.close();
                PEERS.clear();
                meet(Map.of());
            }
            return;
        }
        if (now == null) {
            if (triedAt != 0 && System.nanoTime() - triedAt < 30_000_000_000L) {
                return;
            }
            triedAt = System.nanoTime();
            try {
                net = now = new Net(mc);
                LOG.info("Home network: looking for other games");
            } catch (IOException e) {
                LOG.warn("Home network: this computer doesn't allow it: {}", e.toString());
                return;
            }
        }
        boolean share = Feature.PEERS.on();
        IntegratedServer server = Friends.hosting ? mc.getSingleplayerServer() : null;
        String title = server == null ? "" : server.getWorldData().getLevelName().replaceAll("[\\p{Cntrl}\u00a7]", "");
        Me me = new Me(mc.getUser().getProfileId().toString().replace("-", ""), mc.getUser().getName(), Friends.version(), share ? emote : "", turn, since,
                title.substring(0, Math.min(60, title.length())), server == null ? 0 : server.getPort(), server == null ? 0 : server.getPlayerCount(),
                server == null ? 0 : server.getMaxPlayers());
        if (!me.equals(mine)) {
            mine = me;
            now.wake();
        }
        long time = System.nanoTime();
        PEERS.values().removeIf(p -> time - p.seen > GONE);
        Map<UUID, Peer> there = new HashMap<>();
        if (share && mc.player != null && mc.getConnection() != null) {
            for (Peer p : PEERS.values()) {
                UUID who = inWorld(mc, p.says);
                if (who != null && !who.equals(mc.player.getUUID())) {
                    there.put(who, p);
                }
            }
        }
        meet(there);
        there.forEach((who, p) -> {
            Integer before = SHOWN.put(p.says.from, p.says.turn);
            if (before == null ? !p.says.emote.isEmpty() : before != p.says.turn) {
                Emotes.shown(who, p.says.emote, p.says.age + (time - p.seen) / 1_000_000);
            }
        });
    }

    private static void meet(Map<UUID, Peer> there) {
        boolean others = !there.keySet().equals(here.keySet());
        here = Map.copyOf(there);
        if (others) {
            Set<String> left = new HashSet<>();
            there.values().forEach(p -> left.add(p.says.from));
            SHOWN.keySet().retainAll(left);
            Emotes.atHome(here.keySet());
        }
    }

    /** Without internet, Minecraft lets them in under another id that it makes from the name. */
    private static UUID inWorld(Minecraft mc, Packet p) {
        UUID usual = Friends.uuid(p.id);
        if (mc.getConnection().getPlayerInfo(usual) != null) {
            return usual;
        }
        UUID offline = UUIDUtil.createOfflinePlayerUUID(p.name);
        return mc.getConnection().getPlayerInfo(offline) != null ? offline : null;
    }

    /** Your own emote, or nothing when it stops. */
    static void dances(String id) {
        if (id.isEmpty() && emote.isEmpty()) {
            return;
        }
        emote = id;
        since = System.nanoTime();
        turn++;
        if (PiEmote.isId(id) && DANCED.size() < 200) {
            DANCED.add(id);
        }
    }

    // Worlds

    static List<Friends.World> worlds() {
        List<Friends.World> worlds = new ArrayList<>();
        for (Peer p : PEERS.values()) {
            if (p.says.world != null) {
                Friends.World w = new Friends.World();
                w.host = p.says.id;
                w.name = p.says.name;
                w.title = p.says.world.title;
                w.version = p.says.version;
                w.players = p.says.world.players;
                w.most = p.says.world.most;
                w.home = true;
                worlds.add(w);
            }
        }
        worlds.sort(java.util.Comparator.comparing(w -> w.host));
        return worlds;
    }

    /** Where the world of this player can be reached directly, or null. */
    static InetSocketAddress door(String host) {
        return PEERS.values().stream().filter(p -> p.says.world != null && p.says.id.equals(host)).findFirst()
                .map(p -> new InetSocketAddress(p.at, p.says.world.port)).orElse(null);
    }

    /** A firewall can be in the way. Not for the main thread. */
    static boolean reaches(InetSocketAddress door) {
        try (Socket socket = new Socket()) {
            socket.connect(door, 2000);
            return true;
        } catch (IOException e) {
            LOG.info("Home network: no way to {}: {}", door, e.toString());
            return false;
        }
    }

    // Added emotes

    /** Gets one from whoever does it right now. Returns whether someone does. */
    static boolean fetch(Minecraft mc, String id) {
        Peer peer = here.values().stream().filter(p -> p.says.emote.equals(id) && p.says.files > 0).findFirst().orElse(null);
        if (peer == null) {
            return false;
        }
        Tunnel.start("emote from home", () -> {
            try (Socket socket = new Socket()) {
                socket.connect(new InetSocketAddress(peer.at, peer.says.files), PATIENCE);
                socket.setSoTimeout(PATIENCE);
                DataOutputStream to = new DataOutputStream(socket.getOutputStream());
                to.writeUTF(id);
                DataInputStream from = new DataInputStream(socket.getInputStream());
                long size = from.readLong();
                if (size > 8) {
                    byte[] piece = new byte[1 << 15];
                    Added.take(mc, id, most -> {
                        int got = from.read(piece, 0, (int) Math.min(most, piece.length));
                        if (got <= 0) {
                            throw new IOException("It ended too early");
                        }
                        return java.util.Arrays.copyOf(piece, got);
                    }, size);
                }
            } catch (PiEmote.Problem | RuntimeException e) {
                LOG.info("Emotes: someone's emote can't be read: {}", e.getMessage());
            }
        });
        return true;
    }

    /** Its sockets and threads. */
    private static final class Net {
        private final Minecraft mc;
        private final MulticastSocket ears;
        private final MulticastSocket mouth; // answers come back to it
        private final ServerSocket files;
        private final InetAddress group;
        private final Semaphore busy = new Semaphore(4);
        private final Set<String> joined = new HashSet<>();
        private volatile boolean closed;
        private int urgent = 3; // packets to send quickly, since some get lost

        Net(Minecraft mc) throws IOException {
            this.mc = mc;
            group = InetAddress.getByName(GROUP);
            MulticastSocket in = null;
            MulticastSocket out = null;
            ServerSocket door;
            try {
                in = new MulticastSocket(PORT); // several games on one computer can share it
                out = new MulticastSocket(0);
                out.setTimeToLive(1);
                door = new ServerSocket(0);
            } catch (IOException e) {
                if (in != null) {
                    in.close();
                }
                if (out != null) {
                    out.close();
                }
                throw e;
            }
            ears = in;
            mouth = out;
            files = door;
            thread("ears", () -> listen(ears));
            thread("answers", () -> listen(mouth));
            thread("files", this::serve);
            thread("mouth", this::talk);
        }

        private interface Work {
            void run() throws IOException, InterruptedException;
        }

        private void thread(String name, Work work) {
            Thread t = new Thread(() -> {
                try {
                    work.run();
                } catch (IOException | RuntimeException e) {
                    if (!closed) {
                        LOG.warn("Home network: {} stopped", name, e);
                    }
                } catch (InterruptedException e) {
                    Thread.currentThread().interrupt();
                }
            }, "Pi Client home " + name);
            t.setDaemon(true);
            t.start();
        }

        synchronized void wake() {
            urgent = 3;
            notifyAll();
        }

        void close() {
            closed = true;
            wake(); // it says goodbye and closes the rest
        }

        private static boolean local(InetAddress a) {
            return a.isSiteLocalAddress() || a.isLinkLocalAddress() || a.isLoopbackAddress();
        }

        private static List<NetworkInterface> networks() throws IOException {
            List<NetworkInterface> all = new ArrayList<>();
            for (NetworkInterface one : Collections.list(NetworkInterface.getNetworkInterfaces())) {
                try {
                    if (one.isUp() && !one.isLoopback() && !one.isPointToPoint() && one.supportsMulticast()
                            && one.inetAddresses().anyMatch(a -> a instanceof java.net.Inet4Address && a.isSiteLocalAddress())) {
                        all.add(one);
                    }
                } catch (IOException e) {
                    // it has just gone
                }
            }
            return all;
        }

        private void talk() throws IOException, InterruptedException {
            try {
                while (!closed) {
                    send(false);
                    synchronized (this) {
                        boolean quick = --urgent > 0;
                        if (!closed) {
                            wait(quick ? 120 : EVERY);
                        }
                    }
                }
                send(true);
            } finally {
                ears.close();
                mouth.close();
                files.close();
            }
        }

        private void send(boolean bye) {
            Me me = mine;
            Packet p = new Packet();
            p.pimc = 1;
            p.from = SELF;
            p.bye = bye;
            p.id = me == null ? "0".repeat(32) : me.id;
            p.name = me == null ? "nobody" : me.name;
            p.version = me == null ? "0" : me.version;
            p.emote = me == null ? "" : me.emote;
            p.files = files.getLocalPort();
            if (me != null) {
                p.turn = me.turn;
                p.age = me.emote.isEmpty() ? 0 : (System.nanoTime() - me.since) / 1_000_000;
                if (me.port > 0) {
                    p.world = new Open();
                    p.world.title = me.title;
                    p.world.port = me.port;
                    p.world.players = me.players;
                    p.world.most = me.most;
                }
            } else if (!bye) {
                return;
            }
            byte[] data = GSON.toJson(p).getBytes(StandardCharsets.UTF_8);
            try {
                for (NetworkInterface one : networks()) {
                    if (joined.add(one.getName())) {
                        try {
                            ears.joinGroup(new InetSocketAddress(group, PORT), one);
                        } catch (IOException e) {
                            joined.remove(one.getName());
                        }
                    }
                    try {
                        mouth.setNetworkInterface(one);
                        mouth.send(new DatagramPacket(data, data.length, group, PORT));
                    } catch (IOException e) {
                        joined.remove(one.getName()); // the cable or the Wi-Fi is gone
                    }
                }
            } catch (IOException e) {
                return;
            }
            for (Peer to : PEERS.values()) { // Wi-Fi loses many packets to all, and few to one
                try {
                    mouth.send(new DatagramPacket(data, data.length, to.at, to.port));
                } catch (IOException | IllegalArgumentException e) {
                    // it has just gone
                }
            }
        }

        private void listen(DatagramSocket socket) throws IOException {
            byte[] room = new byte[LARGEST + 1];
            while (!closed) {
                DatagramPacket packet = new DatagramPacket(room, room.length);
                try {
                    socket.receive(packet);
                } catch (IOException e) {
                    if (closed || socket.isClosed()) {
                        return;
                    }
                    continue; // Windows tells this way that someone we wrote to is gone
                }
                if (packet.getLength() <= LARGEST && packet.getPort() > 0 && local(packet.getAddress())) {
                    heard(new String(room, 0, packet.getLength(), StandardCharsets.UTF_8), packet.getAddress(), packet.getPort());
                }
            }
        }

        private void heard(String text, InetAddress at, int port) {
            Packet p;
            try {
                p = GSON.fromJson(text, Packet.class);
            } catch (JsonSyntaxException e) {
                return;
            }
            if (p == null || !p.fine() || p.from.equals(SELF) || closed) {
                return;
            }
            Peer before = PEERS.get(p.from);
            if (before != null && !before.at.equals(at) && System.nanoTime() - before.seen < 3L * EVERY * 1_000_000) {
                return; // the same game through another network, or someone who pretends
            }
            if (p.bye) {
                PEERS.remove(p.from);
                return;
            }
            if (before == null) {
                if (PEERS.size() >= MOST_PEERS) {
                    return;
                }
                LOG.info("Home network: found the game of {}", p.name);
            }
            if (before != null && (p.turn < before.says.turn || p.turn == before.says.turn && p.age < before.says.age)) {
                return; // an old one that took long
            }
            PEERS.put(p.from, new Peer(p, at, port, System.nanoTime()));
            if (before == null) {
                wake(); // so that it knows us at once
            }
        }

        /** Gives emotes that you added and did, to games that are here. */
        private void serve() throws IOException {
            while (!closed) {
                Socket guest;
                try {
                    guest = files.accept();
                } catch (IOException e) {
                    if (closed || files.isClosed()) {
                        return;
                    }
                    continue;
                }
                if (PEERS.values().stream().noneMatch(p -> p.at.equals(guest.getInetAddress())) || !busy.tryAcquire()) {
                    guest.close();
                    continue;
                }
                Tunnel.start("emote to home", () -> {
                    try (guest) {
                        guest.setSoTimeout(PATIENCE);
                        String id = new DataInputStream(guest.getInputStream()).readUTF();
                        PiEmote emote = DANCED.contains(id) ? mc.submit(() -> Added.mine(id)).join() : null;
                        DataOutputStream to = new DataOutputStream(new BufferedOutputStream(guest.getOutputStream(), 1 << 15));
                        to.writeLong(emote == null ? 0 : emote.size());
                        if (emote != null) {
                            emote.write((data, size) -> to.write(data, 0, size));
                        }
                        to.flush();
                    } finally {
                        busy.release();
                    }
                });
            }
        }
    }
}
