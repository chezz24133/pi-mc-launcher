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
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Consumer;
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
    private static final long MOST_BYTES_OF_OTHERS = 1L << 30; // long sounds are in files
    private static final long FREE = 1L << 30; // bytes to leave on the disk
    private static final long UNSEEN = 10_000_000_000L; // nanoseconds until a long sound that nobody needs stops coming
    private static final long SHORT = 1 << 20;
    private static final long ASK_AGAIN = 20_000_000_000L; // nanoseconds
    private static final Map<String, PiEmote> MINE = new LinkedHashMap<>();
    private static final Map<String, PiEmote> OTHERS = new LinkedHashMap<>(16, 0.75f, true) {
        @Override
        protected boolean removeEldestEntry(Map.Entry<String, PiEmote> eldest) {
            return size() > MOST_OF_OTHERS || size() > 1 && values().stream().mapToLong(PiEmote::size).sum() > MOST_BYTES_OF_OTHERS;
        }
    };
    private static final Map<String, Long> ASKED = new HashMap<>();

    /** Those that someone near does right now. For every thread. */
    static volatile Set<String> danced = Set.of();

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
                String name = file.getFileName().toString();
                String id = name.substring(0, name.length() - END.length());
                keep(PiEmote.open(file, PiEmote.isId(id) ? id : null));
            } catch (IOException | PiEmote.Problem | RuntimeException e) {
                LOG.warn("Could not read the emote {}: {}", file.getFileName(), e.getMessage());
            }
        }
        LOG.info("Emotes: {} added", MINE.size());
    }

    /** The launcher can add and delete some while the game runs. Told by the main thread when it has changed. */
    static void refresh(Minecraft mc) {
        Set<String> known = Set.copyOf(MINE.keySet());
        Tunnel.start("emote folder", () -> {
            Map<String, Path> there = new LinkedHashMap<>();
            try (Stream<Path> all = Files.list(FOLDER)) {
                all.forEach(file -> {
                    String name = file.getFileName().toString();
                    if (name.endsWith(END) && PiEmote.isId(name.substring(0, name.length() - END.length()))) {
                        there.put(name.substring(0, name.length() - END.length()), file);
                    }
                });
            } catch (java.nio.file.NoSuchFileException e) {
                // none yet
            }
            List<PiEmote> fresh = new ArrayList<>();
            for (Map.Entry<String, Path> one : there.entrySet()) {
                if (!known.contains(one.getKey()) && known.size() + fresh.size() < MOST) {
                    try {
                        fresh.add(PiEmote.open(one.getValue(), one.getKey()));
                    } catch (IOException | PiEmote.Problem | RuntimeException e) {
                        LOG.warn("Could not read the emote {}: {}", one.getKey(), e.getMessage());
                    }
                }
            }
            List<String> gone = known.stream().filter(id -> !there.containsKey(id)).toList();
            if (fresh.isEmpty() && gone.isEmpty()) {
                return;
            }
            mc.execute(() -> {
                fresh.forEach(Added::keep);
                for (String id : gone) {
                    if (!Files.exists(FOLDER.resolve(id + END))) {
                        MINE.remove(id);
                        Emote.ALL.remove(id);
                    }
                }
                LOG.info("Emotes: the launcher added {} and deleted {}", fresh.size(), gone.size());
            });
        });
    }

    private static void keep(PiEmote e) {
        MINE.put(e.id, e);
        Emote.ALL.put(e.id, e.emote);
    }

    /** told: what went wrong, or nothing. On the main thread, once it is saved. */
    static void add(Minecraft mc, PiEmote e, Consumer<String> told) {
        if (MINE.size() >= MOST) {
            told.accept("You have " + MOST + " of them. Delete one first");
            return;
        }
        Tunnel.start("emote saver", () -> {
            try {
                PiEmote whole = e.with(e.sound, null);
                Path file = FOLDER.resolve(whole.id + END);
                if (!Files.exists(file)) {
                    Files.createDirectories(FOLDER);
                    Path temp = FOLDER.resolve(whole.id + ".tmp");
                    try (OutputStream to = Files.newOutputStream(temp)) {
                        whole.write((data, size) -> to.write(data, 0, size));
                    }
                    Files.move(temp, file, StandardCopyOption.REPLACE_EXISTING);
                }
                PiEmote saved = PiEmote.open(file, whole.id);
                mc.execute(() -> {
                    keep(saved);
                    LOG.info("Emotes: added {} with {} s of sound", saved.id, (long) saved.soundPieces() * PiEmote.PACKET / PiEmote.RATE);
                    told.accept("");
                });
            } catch (IOException | PiEmote.Problem | RuntimeException problem) {
                LOG.warn("Could not save an emote", problem);
                mc.execute(() -> told.accept("It could not be saved: " + problem.getMessage()));
            }
        });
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
        if (other != null && other.sound.broken()) { // the connection was lost on the way
            OTHERS.remove(id);
            return null;
        }
        return other == null ? null : other.emote;
    }

    // Between players

    /** Asks for an emote of someone else. Returns whether it may come. */
    static boolean ask(String id) {
        if (!PiEmote.isId(id) || !Feature.OTHERS_EMOTES.on()) {
            return false;
        }
        long now = System.nanoTime();
        ASKED.values().removeIf(at -> now - at > ASK_AGAIN);
        if (ASKED.containsKey(id)) {
            return true;
        }
        if (!Home.fetch(Minecraft.getInstance(), id)) {
            if (!Friends.emotes) {
                return false;
            }
            Friends.send("emote_get", "id", id);
        }
        ASKED.put(id, now);
        return true;
    }

    /** Someone near wants to see one of yours. */
    static void give(String id, String ticket) {
        PiEmote mine = MINE.get(id);
        if (mine == null) {
            return;
        }
        Tunnel.start("emote sender", () -> {
            try (Wire wire = Wire.open(Friends.SERVER + "/emote")) {
                wire.send(ticket + " " + mine.size());
                mine.write(wire::send);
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
                long size = wire.receive() instanceof String text && text.matches("\\d{1,12}") ? Long.parseLong(text) : 0;
                if (size > 8) {
                    take(mc, id, most -> next(wire, most), size);
                }
            } catch (PiEmote.Problem | RuntimeException e) {
                LOG.info("Emotes: someone's emote can't be read: {}", e.getMessage());
            }
        });
    }

    interface Source {
        byte[] next(long most) throws IOException, InterruptedException;
    }

    static PiEmote mine(String id) {
        return MINE.get(id);
    }

    /** The moves come first, so they can be seen while the sound is still on its way. */
    static void take(Minecraft mc, String id, Source from, long size) throws IOException, InterruptedException, PiEmote.Problem {
        MessageDigest hash = PiEmote.hash();
        ByteArrayOutputStream start = new ByteArrayOutputStream();
        int text = -1;
        while (text < 0 || start.size() < 8 + text) {
            byte[] piece = from.next(size - start.size());
            hash.update(piece);
            start.write(piece);
            if (text < 0 && start.size() >= 8) {
                text = PiEmote.textSize(Arrays.copyOf(start.toByteArray(), 8), size);
            }
        }
        byte[] first = start.toByteArray();
        long rest = size - 8 - text;
        if (rest > SHORT) {
            Files.createDirectories(FOLDER);
            if (Files.getFileStore(FOLDER).getUsableSpace() < rest + FREE) {
                LOG.info("Emotes: no room on the disk for the sound of {}", id);
                return;
            }
        }
        Sound sound = Sound.coming(FOLDER, rest);
        PiEmote emote = new PiEmote(Arrays.copyOfRange(first, 8, 8 + text), sound, id);
        long got = first.length;
        sound.add(first, 8 + text, first.length - 8 - text);
        boolean more = got < size;
        if (more) {
            show(mc, emote);
        }
        try {
            long seen = System.nanoTime();
            while (got < size) {
                byte[] piece = from.next(size - got);
                hash.update(piece);
                sound.add(piece, 0, piece.length);
                got += piece.length;
                long now = System.nanoTime();
                seen = danced.contains(id) ? now : seen;
                if (now - seen > UNSEEN && size - got > SHORT) {
                    throw new IOException("Nobody does it any more");
                }
            }
        } catch (IOException | RuntimeException e) {
            sound.breakOff();
            throw e;
        }
        if (!PiEmote.id(hash).equals(id)) { // another one than they said
            sound.breakOff();
            mc.execute(() -> OTHERS.remove(id, emote));
            return;
        }
        sound.finish();
        if (!more) {
            show(mc, emote);
        }
        LOG.info("Emotes: all of {} is here", id);
    }

    private static byte[] next(Wire wire, long most) throws IOException, InterruptedException {
        while (true) {
            if (wire.receive() instanceof ByteBuffer piece) {
                if (piece.remaining() > most) {
                    throw new IOException("That was too much");
                }
                return Arrays.copyOf(piece.array(), piece.remaining());
            }
        }
    }

    private static void show(Minecraft mc, PiEmote emote) {
        mc.execute(() -> {
            OTHERS.put(emote.id, emote);
            ASKED.remove(emote.id);
            LOG.info("Emotes: got {} with {} pieces of sound", emote.id, emote.soundPieces());
            Emotes.came(emote.id);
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

    /** All of it runs on the main thread, but the first. */
    interface Hearing {
        boolean wanted();

        void progress(double seconds);

        /** problem: empty if it worked. more: the file goes on after this. */
        void done(Sound sound, boolean more, String problem);
    }

    /** Turns any file with sound in it into the sound of an emote, with the launcher's help. seconds: 0 for all of it. */
    static void sound(Minecraft mc, Path file, double start, double seconds, Hearing told) {
        List<String> command = command();
        if (command.isEmpty()) {
            told.done(null, false, "Sounds need PiMC Launcher to start the game");
            return;
        }
        if (file.toString().contains("\n")) {
            told.done(null, false, "Give this file another name");
            return;
        }
        Tunnel.start("sound file", () -> {
            Sound sound = null;
            boolean more = false;
            String problem = "The launcher could not read this file";
            try {
                Process reader = new ProcessBuilder(command).redirectError(ProcessBuilder.Redirect.DISCARD).start();
                try (OutputStream to = reader.getOutputStream(); DataInputStream from = new DataInputStream(reader.getInputStream())) {
                    to.write((file.toAbsolutePath() + "\n" + start + "\n" + seconds + "\n").getBytes(StandardCharsets.UTF_8));
                    to.flush();
                    Sound coming = Sound.coming(FOLDER, -1);
                    Sound.Maker maker = new Sound.Maker(coming);
                    long samples = 0;
                    while (told.wanted()) {
                        int kind = from.readUnsignedByte();
                        int size = from.readInt();
                        if (size < 0 || size > 1 << 22) {
                            break;
                        }
                        byte[] data = from.readNBytes(size);
                        if (kind == Video.SOUND) {
                            short[] some = new short[size / 2];
                            ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN).asShortBuffer().get(some);
                            maker.add(some);
                            samples += some.length;
                            double now = (double) samples / PiEmote.RATE;
                            mc.execute(() -> told.progress(now));
                        } else {
                            more = size > 0;
                            problem = kind == Video.END ? "" : new String(data, StandardCharsets.UTF_8);
                            maker.finish();
                            sound = coming.pieces() > 0 ? coming : null;
                            break;
                        }
                    }
                } finally {
                    reader.destroy();
                }
            } catch (IOException e) {
                LOG.info("Emotes: {}", e.toString());
            }
            Sound got = sound;
            boolean goesOn = more;
            String why = sound == null && problem.isEmpty() ? "There is no sound in this file" : problem;
            mc.execute(() -> told.done(why.isEmpty() ? got : null, goesOn, why));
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
