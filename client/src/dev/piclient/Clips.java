package dev.piclient;

import java.io.BufferedReader;
import java.io.DataOutputStream;
import java.io.BufferedOutputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;
import javax.imageio.ImageIO;
import javax.imageio.ImageWriter;
import net.minecraft.client.Minecraft;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/**
 * The last half minute of what you saw, without chat and menus. It is only in the memory of this computer until you press the key. Then
 * the launcher (media.py) makes a video of it.
 */
public final class Clips {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final boolean TEST = Boolean.getBoolean("piclient.test");
    static final int W = 854;
    static final int H = 480;
    static final long PAUSE = 50_000_000L; // 20 pictures a second
    private static final long LENGTH = 30_000_000_000L;
    private static final long MOST = 96 << 20; // bytes of pictures in memory
    private static final long AGAIN = 20_000_000_000L; // the key opens the window for so long after a clip
    private static final int WAITING = 2; // pictures that may wait to be packed

    private record Frame(byte[] jpeg, long time) {}

    private static final ArrayDeque<Frame> FRAMES = new ArrayDeque<>(); // whoever uses it holds its lock
    private static long bytes;
    private static final AtomicInteger PACKING = new AtomicInteger();
    private static ImageWriter writer; // only for the packing thread
    private static volatile boolean saving;
    private static long saved;
    private static java.util.concurrent.ExecutorService packer;

    /** What the server made of a file here: the id behind its address. */
    static final Map<String, String> LINKS = new HashMap<>();
    static boolean possible; // the friends server takes clips
    private static String site = "";

    private Clips() {}

    static void server(String address) {
        possible = address != null && address.matches("https?://[A-Za-z0-9.:-]{1,100}");
        site = possible ? address : "";
        LINKS.clear();
    }

    static boolean canRecord() {
        return Integer.getInteger("piclient.clip", 0) > 0;
    }

    static boolean recording(Minecraft mc) {
        return Feature.REPLAY.on() && canRecord() && mc.level != null;
    }

    /** Each picture, on the game's thread. */
    static void filmed(int[] colors) {
        long now = System.nanoTime();
        if (PACKING.get() >= WAITING) {
            return; // this computer is too slow for all of them
        }
        PACKING.incrementAndGet();
        if (packer == null) {
            packer = java.util.concurrent.Executors.newSingleThreadExecutor(work -> {
                Thread thread = new Thread(work, "Pi Client replay");
                thread.setDaemon(true);
                thread.setPriority(Thread.MIN_PRIORITY);
                return thread;
            });
        }
        packer.execute(() -> {
            try {
                if (writer == null) {
                    writer = ImageIO.getImageWritersByFormatName("jpeg").next();
                }
                keep(new Frame(Broadcast.jpeg(writer, colors, W, H, 0.78f), now));
            } catch (IOException e) {
                LOG.debug("Replay: {}", e.toString());
            } finally {
                PACKING.decrementAndGet();
            }
        });
    }

    private static void keep(Frame frame) {
        synchronized (FRAMES) {
            FRAMES.add(frame);
            bytes += frame.jpeg.length;
            while (!FRAMES.isEmpty() && (frame.time - FRAMES.peekFirst().time > LENGTH || bytes > MOST)) {
                bytes -= FRAMES.removeFirst().jpeg.length;
            }
        }
    }

    static void tick(Minecraft mc) {
        if (!recording(mc)) {
            synchronized (FRAMES) {
                FRAMES.clear();
                bytes = 0;
            }
        }
    }

    static Path folder(Minecraft mc) {
        return mc.gameDirectory.toPath().resolve("clips");
    }

    /** The key: saves a clip. Right after that: shows it. */
    static void press(Minecraft mc) {
        if (saving) {
            return;
        }
        if (saved != 0 && System.nanoTime() - saved < AGAIN || !recording(mc)) {
            saved = 0;
            Compat.setScreen(mc, new ClipsScreen(null));
            return;
        }
        List<Frame> frames;
        synchronized (FRAMES) {
            frames = new ArrayList<>(FRAMES);
        }
        if (frames.size() < 10) {
            PiClient.flash("There is nothing to save yet", 3);
            return;
        }
        saving = true;
        long length = (frames.getLast().time - frames.getFirst().time) / 1_000_000_000L + 1;
        PiClient.flash("Saving the last " + length + " seconds…", 10);
        Path file = folder(mc).resolve("clip-" + LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyy-MM-dd_HH.mm.ss")) + ".webm");
        Tunnel.start("clip", () -> {
            String problem;
            try {
                Files.createDirectories(file.getParent());
                problem = film(frames, file);
            } catch (IOException e) {
                problem = "The clip could not be saved";
                LOG.warn("Replay: could not save a clip", e);
            }
            String said = problem;
            mc.execute(() -> {
                saving = false;
                if (said.isEmpty()) {
                    saved = System.nanoTime();
                    LOG.info("Replay: saved {} seconds, {} pictures", length, frames.size());
                }
                PiClient.flash(said.isEmpty() ? "Clip saved. Press " + Compat.key(Settings.clipKey).getDisplayName().getString() + " again to share it" : said, 8);
            });
        });
    }

    private static String film(List<Frame> frames, Path file) throws IOException {
        List<String> command = new ArrayList<>();
        for (int i = 0; i < Integer.getInteger("piclient.clip", 0); i++) {
            command.add(System.getProperty("piclient.clip." + i, ""));
        }
        Process helper = new ProcessBuilder(command).redirectError(ProcessBuilder.Redirect.DISCARD).start();
        try (BufferedReader from = new BufferedReader(new InputStreamReader(helper.getInputStream(), StandardCharsets.UTF_8))) {
            try (DataOutputStream to = new DataOutputStream(new BufferedOutputStream(helper.getOutputStream(), 1 << 16))) {
                byte[] name = file.toString().getBytes(StandardCharsets.UTF_8);
                to.writeInt(name.length);
                to.write(name);
                long first = frames.getFirst().time;
                for (Frame frame : frames) {
                    to.writeInt((int) ((frame.time - first) / 1_000_000));
                    to.writeInt(frame.jpeg.length);
                    to.write(frame.jpeg);
                }
            } catch (IOException e) {
                LOG.debug("Replay: {}", e.toString()); // it says why below
            }
            String answer = from.readLine();
            return answer == null ? "The clip could not be made" : answer.equals("done") ? "" : answer;
        } finally {
            helper.destroy();
        }
    }

    // Sharing

    /** The address behind a file that has one. */
    static String address(String file) {
        String id = LINKS.get(file);
        return id == null ? "" : site + "/clip/" + id;
    }

    static String page(String id) {
        return id.matches("[A-Za-z0-9_-]{12,40}") && !site.isEmpty() ? site + "/clip/" + id : "";
    }

    /** From the server: it has the file now. */
    static void linked(Minecraft mc, String file, String id, boolean party) {
        if (page(id).isEmpty()) {
            return;
        }
        LINKS.put(file, id);
        if (TEST) {
            LOG.info("Replay: link {}", id);
        }
        if (!party) {
            mc.keyboardHandler.setClipboard(page(id));
            Friends.notice("Link copied. It works for a day, for everyone who has it");
        }
    }

    static void unlink(String file) {
        String id = LINKS.remove(file);
        if (id != null) {
            Friends.send("end_link", "id", id);
            Friends.notice("The link doesn't work any more");
        }
    }
}
