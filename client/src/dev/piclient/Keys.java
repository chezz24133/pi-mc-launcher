package dev.piclient;

import com.google.gson.Gson;
import com.google.gson.JsonElement;
import com.google.gson.JsonObject;
import com.google.gson.JsonParser;
import com.google.gson.reflect.TypeToken;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.GeneralSecurityException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.HexFormat;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.BiConsumer;
import net.fabricmc.loader.api.FabricLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * Who has which keys, and what to do with messages and calls. The same as Circle and CallKeys in the launcher's secret.py.
 * A message to a big party takes a moment to lock, so the game's main thread only looks at the fields here and never waits.
 */
final class Keys {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final Gson GSON = new Gson();
    private static final String UNSEEN = "[\\x00-\\x1f\\x7f-\\x9f\\u00a7\\u200b-\\u200f\\u2028-\\u202e\\u2060-\\u2069\\ufeff]";
    private static final int LONGEST_TEXT = 256;
    private static final int MOST_KNOWN = 24;
    private static final long SWITCH = 700_000_000L; // until a new key for a call is used, so that it is there before the first packet
    // The launcher's own key if it started the game, so that both are one device
    private static final Path FILE = Path.of(System.getProperty("piclient.key",
            FabricLoader.getInstance().getConfigDir().resolve("pi-client-friends-key").toString()));
    private static final Path KNOWN = FILE.resolveSibling("friends_known.json");
    private static final ExecutorService WORK = Executors.newSingleThreadExecutor(work -> {
        Thread thread = new Thread(work, "Pi Client locks");
        thread.setDaemon(true);
        return thread;
    });

    private static volatile Secret device;
    private static volatile Map<String, List<String>> known = Map.of();
    private static volatile Map<String, List<String>> now = Map.of(); // what the server says
    private static final Set<String> READ = new HashSet<>(); // ids of messages, so that none comes twice
    private static volatile List<String> party = List.of();
    private static final Map<String, String> NAMES = new ConcurrentHashMap<>();
    private static volatile String me = "";
    private static volatile boolean on; // this server knows how
    static volatile CallKeys call;

    private Keys() {}

    /** On the thread of the connection. Opens what is encrypted; null if nothing is left for the game. */
    static synchronized JsonObject hear(JsonObject message, BiConsumer<String, Object[]> send, java.util.function.Consumer<String> news) {
        switch (message.get("t").getAsString()) {
            case "welcome" -> {
                on = message.has("keys") && ready();
                if (on) {
                    me = message.get("id").getAsString();
                    now = Map.of();
                    send.accept("key", new Object[] {"key", device.key});
                }
            }
            case "state" -> {
                List<String> members = new ArrayList<>();
                for (String group : List.of("friends", "party")) {
                    for (JsonElement one : message.has(group) ? message.getAsJsonArray(group) : List.<JsonElement>of()) {
                        JsonObject person = one.getAsJsonObject();
                        NAMES.put(person.get("id").getAsString(), person.get("name").getAsString());
                        if (group.equals("party")) {
                            members.add(person.get("id").getAsString());
                        }
                    }
                }
                party = members;
            }
            case "keys" -> {
                if (on) {
                    Map<String, List<String>> told = new HashMap<>();
                    message.getAsJsonObject("of").entrySet().forEach(e -> told.put(e.getKey(),
                            e.getValue().getAsJsonArray().asList().stream().map(JsonElement::getAsString).filter(Secret::isKey).toList()));
                    now = told;
                    told.forEach((who, keys) -> add(who, keys, news));
                }
                return null;
            }
            case "say" -> {
                return read(message, news);
            }
            case "media" -> {
                call = on ? new CallKeys() : null;
                if (on) {
                    send.accept("call_ready", new Object[] {"nonce", call.nonce});
                }
            }
            case "call" -> {
                if (on && call != null) {
                    call.update(message, send, news);
                }
            }
            case "call_key" -> {
                if (on && call != null) {
                    call.got(message);
                }
                return null;
            }
            default -> { }
        }
        return message;
    }

    private static boolean ready() {
        if (device == null) {
            try {
                device = Secret.load(FILE);
            } catch (GeneralSecurityException | IOException e) {
                LOG.warn("Friends: no encryption, the key could not be made", e);
                return false;
            }
            known = load();
        }
        return true;
    }

    private static Map<String, List<String>> load() {
        try {
            Map<String, List<String>> all = GSON.fromJson(Files.readString(KNOWN), new TypeToken<Map<String, List<String>>>() {}.getType());
            return all == null ? new ConcurrentHashMap<>() : new ConcurrentHashMap<>(all);
        } catch (IOException | RuntimeException e) {
            return new ConcurrentHashMap<>();
        }
    }

    private static void add(String who, List<String> keys, java.util.function.Consumer<String> news) {
        List<String> before = known.getOrDefault(who, List.of());
        List<String> fresh = keys.stream().filter(k -> !before.contains(k)).toList();
        if (fresh.isEmpty()) {
            return;
        }
        known.put(who, joined(before, fresh));
        load().forEach((id, others) -> known.put(id, joined(others, known.getOrDefault(id, List.of())))); // the launcher writes there too
        try {
            Path temp = KNOWN.resolveSibling("friends_known.game.tmp");
            Files.writeString(temp, GSON.toJson(known));
            Files.move(temp, KNOWN, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException e) {
            LOG.debug("Friends: could not remember keys: {}", e.toString());
        }
        if (!before.isEmpty() && fresh.stream().anyMatch(k -> !k.equals(device.key))) {
            news.accept(who);
        }
    }

    private static List<String> joined(List<String> some, List<String> more) {
        List<String> all = new ArrayList<>(some);
        more.stream().filter(k -> !all.contains(k)).forEach(all::add);
        return new ArrayList<>(all.subList(Math.max(0, all.size() - MOST_KNOWN), all.size()));
    }

    private static List<String> keys(String who) {
        List<String> told = now.getOrDefault(who, List.of());
        return told.isEmpty() ? known.getOrDefault(who, List.of()) : told;
    }

    private static List<String> others(String chat) {
        return chat.equals(Friends.PARTY) ? party.stream().filter(w -> !w.equals(me)).toList() : List.of(chat);
    }

    static boolean safe(String chat) {
        return on && (others(chat).isEmpty() || others(chat).stream().anyMatch(w -> !keys(w).isEmpty()));
    }

    /** Names of those who can't read what is encrypted. */
    static String missing(String chat) {
        return !on ? "" : String.join(", ", others(chat).stream().filter(w -> keys(w).isEmpty()).map(w -> NAMES.getOrDefault(w, "Someone")).toList());
    }

    static String code(String who) {
        Set<String> mine = new HashSet<>(now.getOrDefault(me, List.of()));
        mine.add(device.key);
        return Secret.code(me, mine, who, keys(who));
    }

    static void say(String to, String text) {
        WORK.execute(() -> {
            Secret.Box box = null;
            if (safe(to)) {
                List<String> devices = new ArrayList<>(keys(me));
                others(to).forEach(w -> devices.addAll(keys(w)));
                devices.add(device.key);
                JsonObject inside = new JsonObject();
                inside.addProperty("text", text);
                inside.addProperty("id", HexFormat.of().formatHex(Secret.random(8)));
                inside.addProperty("at", System.currentTimeMillis() / 1000);
                try {
                    box = device.lock(Secret.utf8(inside.toString()), "say|" + me + "|" + to, devices);
                } catch (GeneralSecurityException e) {
                    LOG.warn("Friends: a message could not be encrypted, so it was not sent", e);
                    return;
                }
            }
            if (box == null) {
                Friends.send("say", "to", to, "text", text);
            } else {
                Friends.send("say", "to", to, "box", box);
            }
        });
    }

    private static JsonObject read(JsonObject message, java.util.function.Consumer<String> news) {
        String from = message.get("from").getAsString();
        if (!message.has("box") || !on) {
            message.addProperty("odd", on && !from.equals(me) && !keys(from).isEmpty());
            return message;
        }
        try {
            Secret.Box box = GSON.fromJson(message.remove("box"), Secret.Box.class);
            byte[] data = device.unlock(box, "say|" + from + "|" + message.get("to").getAsString());
            JsonObject inside = JsonParser.parseString(new String(data, StandardCharsets.UTF_8)).getAsJsonObject();
            String text = inside.get("text").getAsString().replaceAll(UNSEEN, "").strip();
            if (!READ.add(inside.get("id").getAsString())) {
                return null;
            }
            add(from, List.of(box.p), news);
            message.addProperty("text", text.substring(0, Math.min(text.length(), LONGEST_TEXT * 2)));
            message.addProperty("safe", true);
        } catch (GeneralSecurityException | RuntimeException e) {
            message.addProperty("text", "(A message that this device can't read)");
        }
        return message;
    }

    /** One call. Everyone has a key of their own for what they send, and a new one whenever someone comes or goes. */
    static final class CallKeys {
        private enum State { WAIT, ON, OFF, BLOCKED }

        private record Mine(Secret.Stream stream, long from) {}

        final String nonce = HexFormat.of().formatHex(Secret.random(16)); // says that a key is for this call and not an old one
        private volatile State state = State.WAIT;
        private volatile String missing = "";
        private List<String> signature = List.of();
        private final List<Mine> mine = new ArrayList<>();
        private int number = -1;
        private final Map<String, LinkedHashMap<Integer, Secret.Stream>> theirs = new HashMap<>();

        /** For the player. */
        String about() {
            return switch (state) {
                case WAIT -> "";
                case ON -> missing.isEmpty() ? "Encrypted" : "Encrypted. " + missing + " can't hear you";
                case OFF -> "Not encrypted";
                case BLOCKED -> "Nothing is sent: " + missing + " lost the encryption";
            };
        }

        private synchronized void update(JsonObject message, BiConsumer<String, Object[]> send, java.util.function.Consumer<String> news) {
            List<Call.Member> others = new ArrayList<>();
            for (JsonElement one : message.getAsJsonArray("members")) {
                Call.Member m = GSON.fromJson(one, Call.Member.class);
                if (!m.id.equals(me)) {
                    others.add(m);
                }
            }
            missing = String.join(", ", others.stream().filter(m -> m.key.isEmpty()).map(m -> m.name).toList());
            List<Call.Member> ready = others.stream().filter(m -> !m.key.isEmpty() && !m.nonce.isEmpty()).toList();
            theirs.keySet().removeIf(w -> ready.stream().noneMatch(m -> m.id.equals(w)));
            if (others.stream().allMatch(m -> m.key.isEmpty())) {
                state = others.isEmpty() ? State.WAIT : others.stream().anyMatch(m -> !keys(m.id).isEmpty()) ? State.BLOCKED : State.OFF;
                signature = List.of();
                return;
            }
            if (ready.isEmpty()) {
                state = State.WAIT;
                return;
            }
            List<String> is = ready.stream().map(m -> m.id + m.key + m.nonce).sorted().toList();
            if (is.equals(signature)) {
                state = State.ON;
                return;
            }
            signature = is;
            number = (number + 1) % 256;
            byte[] key = Secret.random(32);
            while (mine.size() > 1) {
                mine.removeFirst();
            }
            mine.add(new Mine(new Secret.Stream(number, key), System.nanoTime() + (mine.isEmpty() ? 0 : SWITCH)));
            state = State.ON;
            for (Call.Member m : ready) {
                try {
                    JsonObject inside = new JsonObject();
                    inside.addProperty("key", Secret.text(key));
                    inside.addProperty("number", number);
                    Secret.Box box = device.lock(Secret.utf8(inside.toString()), "call|" + me + "|" + m.id + "|" + m.nonce, List.of(m.key));
                    add(m.id, List.of(m.key), news);
                    send.accept("call_key", new Object[] {"id", m.id, "box", box});
                } catch (GeneralSecurityException | RuntimeException e) {
                    LOG.debug("Call: no key for {}: {}", m.id, e.toString());
                }
            }
        }

        private synchronized void got(JsonObject message) {
            try {
                String from = message.get("from").getAsString();
                byte[] data = device.unlock(GSON.fromJson(message.get("box"), Secret.Box.class), "call|" + from + "|" + me + "|" + nonce);
                JsonObject inside = JsonParser.parseString(new String(data, StandardCharsets.UTF_8)).getAsJsonObject();
                int which = inside.get("number").getAsInt();
                LinkedHashMap<Integer, Secret.Stream> streams = theirs.computeIfAbsent(from, w -> new LinkedHashMap<>());
                streams.putIfAbsent(which, new Secret.Stream(which, Secret.bytes(inside.get("key").getAsString(), 32)));
                if (streams.size() > 3) {
                    streams.remove(streams.keySet().iterator().next());
                }
            } catch (GeneralSecurityException | RuntimeException e) {
                LOG.debug("Call: a key that does not fit: {}", e.toString());
            }
        }

        /** packet: its kind and what is in it. Null while it would not be safe to send one. */
        synchronized byte[] lock(byte[] packet) {
            if (state == State.OFF) {
                return packet;
            }
            if (state != State.ON) {
                return null;
            }
            if (mine.size() > 1 && System.nanoTime() - mine.get(1).from >= 0) {
                mine.removeFirst();
            }
            try {
                return mine.getFirst().stream.lock(me, packet[0], java.util.Arrays.copyOfRange(packet, 1, packet.length));
            } catch (GeneralSecurityException e) {
                return null;
            }
        }

        /** packet: its kind and what is in it, and so is the answer. Null if it isn't what it should be. */
        synchronized byte[] unlock(String from, byte[] packet) {
            if (packet[0] < Secret.LOCKED) {
                return state == State.OFF ? packet : null;
            }
            Secret.Stream stream = packet.length < 1 + Secret.MEDIA_HEAD + 17 ? null : theirs.getOrDefault(from, new LinkedHashMap<>()).get(packet[1] & 255);
            try {
                byte[] inside = stream == null ? null : stream.unlock(from, packet[0], java.util.Arrays.copyOfRange(packet, 1, packet.length));
                return inside == null ? null : Call.packet(packet[0] - Secret.LOCKED, inside);
            } catch (GeneralSecurityException e) {
                return null;
            }
        }
    }
}
