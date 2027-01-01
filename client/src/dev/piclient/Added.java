package dev.piclient;

import java.io.ByteArrayOutputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Minecraft;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** The emotes you added, and those of others for as long as the game runs. Everything belongs to the main thread, unless it says so. */
public final class Added {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final Path FOLDER = FabricLoader.getInstance().getConfigDir().resolve("pi-client-emotes");
    private static final String END = ".emote";
    private static final int MOST = 100;
    private static final int MOST_OF_OTHERS = 40;
    private static final long ASK_AGAIN = 20_000_000_000L; // nanoseconds
    private static final Map<String, PiEmote> MINE = new LinkedHashMap<>();
    private static final Map<String, PiEmote> OTHERS = new LinkedHashMap<>(16, 0.75f, true) {
        @Override
        protected boolean removeEldestEntry(Map.Entry<String, PiEmote> eldest) {
            return size() > MOST_OF_OTHERS;
        }
    };
    private static final Map<String, Long> ASKED = new HashMap<>();

    private Added() {}

    /** Once, when the game starts. */
    public static void load() {
        if (!Files.isDirectory(FOLDER)) {
            return;
        }
        List<Path> files;
        try (Stream<Path> all = Files.list(FOLDER)) {
            files = all.filter(f -> f.toString().endsWith(END)).sorted(java.util.Comparator.comparing(f -> f.toFile().lastModified())).limit(MOST).toList();
        } catch (IOException e) {
            LOG.warn("Could not read {}", FOLDER, e);
            return;
        }
        for (Path file : files) {
            try {
                if (Files.size(file) <= PiEmote.MOST) {
                    keep(PiEmote.unpack(Files.readAllBytes(file)));
                }
            } catch (IOException | PiEmote.Problem | RuntimeException e) {
                LOG.warn("Could not read the emote {}: {}", file.getFileName(), e.getMessage());
            }
        }
        LOG.info("Emotes: {} added", MINE.size());
    }

    private static void keep(PiEmote e) {
        MINE.put(e.id, e);
        Emote.ALL.put(e.id, e.emote);
    }

    /** Returns what went wrong, or nothing. */
    static String add(PiEmote e) {
        if (MINE.size() >= MOST && !MINE.containsKey(e.id)) {
            return "You have " + MOST + " of them. Delete one first";
        }
        try {
            Files.createDirectories(FOLDER);
            Path temp = FOLDER.resolve(e.id + ".tmp");
            Files.write(temp, e.pack());
            Files.move(temp, FOLDER.resolve(e.id + END), StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException problem) {
            LOG.warn("Could not save an emote", problem);
            return "It could not be saved: " + problem.getMessage();
        }
        keep(e);
        LOG.info("Emotes: added {} with {} s of sound", e.id, e.soundPieces() * PiEmote.PACKET / PiEmote.RATE);
        return "";
    }

    static void delete(String id) {
        try {
            Files.deleteIfExists(FOLDER.resolve(id + END));
        } catch (IOException e) {
            LOG.warn("Could not delete an emote", e);
            return;
        }
        MINE.remove(id);
        Emote.ALL.remove(id);
        Settings.EMOTES.remove(id);
    }

    /** Null if it isn't an added one, or not here yet. */
    static PiEmote get(String id) {
        PiEmote mine = MINE.get(id);
        return mine != null ? mine : OTHERS.get(id);
    }

    /** Any emote that this game knows, or null. */
    static Emote find(String id) {
        Emote usual = Emote.ALL.get(id);
        if (usual != null || !Feature.OTHERS_EMOTES.on()) {
            return usual;
        }
        PiEmote other = OTHERS.get(id);
        return other == null ? null : other.emote;
    }

    // Between players

    /** Asks for an emote of someone else. Returns whether it may come. */
    static boolean ask(String id) {
        if (!PiEmote.isId(id) || !Feature.OTHERS_EMOTES.on() || !Friends.emotes) {
            return false;
        }
        long now = System.nanoTime();
        ASKED.values().removeIf(at -> now - at > ASK_AGAIN);
        if (ASKED.putIfAbsent(id, now) == null) {
            Friends.send("emote_get", "id", id);
        }
        return true;
    }

    /** Someone near wants to see one of yours. */
    static void give(String id, String ticket) {
        PiEmote mine = MINE.get(id);
        if (mine == null) {
            return;
        }
        byte[] data = mine.pack();
        Tunnel.start("emote sender", () -> {
            try (Wire wire = Wire.open(Friends.SERVER + "/emote")) {
                wire.send(ticket + " " + data.length);
                for (int at = 0; at < data.length; at += 1 << 15) {
                    byte[] piece = java.util.Arrays.copyOfRange(data, at, Math.min(data.length, at + (1 << 15)));
                    wire.send(piece, piece.length);
                }
                wire.receive(); // it ends by itself
            }
        });
    }

    static void take(Minecraft mc, String id, String ticket) {
        if (!ASKED.containsKey(id)) {
            return;
        }
        Tunnel.start("emote", () -> {
            try (Wire wire = Wire.open(Friends.SERVER + "/emote")) {
                wire.send(ticket);
                int size = wire.receive() instanceof String text && text.matches("\\d{1,7}") ? Integer.parseInt(text) : 0;
                if (size <= 0 || size > PiEmote.MOST) {
                    return;
                }
                ByteArrayOutputStream all = new ByteArrayOutputStream(size);
                while (all.size() < size) {
                    if (wire.receive() instanceof ByteBuffer piece) {
                        all.write(piece.array(), 0, piece.remaining());
                    }
                }
                byte[] data = all.toByteArray();
                if (data.length != size || !PiEmote.id(data).equals(id)) {
                    return;
                }
                PiEmote emote = PiEmote.unpack(data);
                mc.execute(() -> {
                    OTHERS.put(id, emote);
                    ASKED.remove(id);
                    LOG.info("Emotes: got {} with {} pieces of sound", id, emote.soundPieces());
                    Emotes.came(id);
                });
            } catch (PiEmote.Problem | RuntimeException e) {
                LOG.info("Emotes: someone's emote can't be read: {}", e.getMessage());
            }
        });
    }

    static void forget() {
        ASKED.clear();
    }

    // Files

    private static List<String> command() {
        List<String> parts = new ArrayList<>();
        for (int i = 0; i < Integer.getInteger("piclient.emote-sound", 0); i++) {
            parts.add(System.getProperty("piclient.emote-sound." + i, ""));
        }
        return parts;
    }

    interface Done {
        /** problem: empty if it worked. more: the file goes on after this. */
        void done(byte[] pieces, boolean more, String problem);
    }

    /** Turns any file with sound in it into the sound of an emote, with the launcher's help. done runs on the main thread. */
    static void sound(Minecraft mc, Path file, double start, double seconds, Done done) {
        List<String> command = command();
        if (command.isEmpty()) {
            done.done(null, false, "Sounds need PiMC Launcher to start the game");
            return;
        }
        if (file.toString().contains("\n")) {
            done.done(null, false, "Give this file another name");
            return;
        }
        Tunnel.start("sound file", () -> {
            byte[] sound = null;
            boolean more = false;
            String problem = "The launcher could not read this file";
            try {
                Process reader = new ProcessBuilder(command).redirectError(ProcessBuilder.Redirect.DISCARD).start();
                try (OutputStream to = reader.getOutputStream(); DataInputStream from = new DataInputStream(reader.getInputStream())) {
                    to.write((file.toAbsolutePath() + "\n" + start + "\n" + seconds + "\n").getBytes(StandardCharsets.UTF_8));
                    to.flush();
                    while (true) {
                        int kind = from.readUnsignedByte();
                        int size = from.readInt();
                        if (size < 0 || size > PiEmote.LONGEST_SOUND * PiEmote.RATE * 2) {
                            break;
                        }
                        byte[] data = from.readNBytes(size);
                        if (kind == Video.SOUND) {
                            short[] samples = new short[size / 2];
                            ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(samples);
                            sound = PiEmote.pieces(samples);
                        } else {
                            more = size > 0;
                            problem = kind == Video.END ? "" : new String(data, StandardCharsets.UTF_8);
                            break;
                        }
                    }
                } finally {
                    reader.destroy();
                }
            } catch (IOException e) {
                LOG.info("Emotes: {}", e.toString());
            }
            byte[] got = sound;
            boolean goesOn = more;
            String why = sound == null && problem.isEmpty() ? "There is no sound in this file" : problem;
            mc.execute(() -> done.done(why.isEmpty() ? got : null, goesOn, why));
        });
    }

    /** Writes the example of the guide into a folder for your own ones, and returns where. */
    static Path example() throws IOException {
        Path folder = FabricLoader.getInstance().getGameDir().resolve("my-emotes");
        Files.createDirectories(folder);
        Path file = folder.resolve("my-emote.piemote");
        for (int i = 2; Files.exists(file); i++) {
            file = folder.resolve("my-emote-" + i + ".piemote");
        }
        try (var in = Added.class.getResourceAsStream("/assets/piclient/my-emote.piemote")) {
            if (in == null) {
                throw new IOException("The example is missing");
            }
            Files.copy(in, file);
        }
        return file;
    }
}
