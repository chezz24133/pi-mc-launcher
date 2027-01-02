package dev.piclient;

import com.google.gson.JsonObject;
import java.awt.Graphics2D;
import java.awt.RenderingHints;
import java.awt.image.BufferedImage;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.function.Consumer;
import javax.imageio.IIOImage;
import javax.imageio.ImageIO;
import javax.imageio.ImageReader;
import javax.imageio.ImageWriteParam;
import javax.imageio.ImageWriter;
import javax.imageio.stream.MemoryCacheImageInputStream;
import javax.imageio.stream.MemoryCacheImageOutputStream;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.client.gui.screens.Screen;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** Pictures and places that players show to their party. They wait in the server's memory for half an hour, and only whoever clicks gets them. */
public final class Gifts {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final int MOST = 4 << 20; // bytes, as on the server
    private static final int MOST_CLIP = 10 << 20;
    private static final int WIDEST = 1280;
    private static final int TALLEST = 1280;
    private static final long PATIENCE = 30_000_000_000L;

    /** What the others can open. */
    record Gift(String id, String what, String name, String owner) {
        String title() {
            return what.equals("clip") ? "a clip" : what.equals("place") ? "the place \"" + name + "\" for the title screen" : "a picture";
        }
    }

    private record Waiting(byte[] file, long since) {}

    private static final List<Waiting> MINE = new ArrayList<>(); // until the server wants them
    private static Gift asked;
    private static Screen back;
    static boolean possible;

    private Gifts() {}

    /** Why nothing can be shared right now, or nothing. */
    static String problem() {
        return !Friends.connected() ? "Turn on Friends to share with your party" : Friends.state.party.size() < 2 ? "There is nobody else in your party"
                : !possible ? "The friends server is too old for that" : "";
    }

    private static int soon; // ticks

    /** In a moment, when the menu is gone. */
    static void soon() {
        soon = 4;
    }

    static void tick(Minecraft mc) {
        if (soon > 0 && --soon == 0) {
            picture(mc);
        }
    }

    /** What is on the screen right now. */
    public static void picture(Minecraft mc) {
        if (!problem().isEmpty()) {
            PiClient.flash(problem(), 3);
            return;
        }
        Screenshot.takeScreenshot(Compat.mainTarget(mc), image -> {
            int w = image.getWidth();
            int h = image.getHeight();
            int[] colors;
            try (image) {
                colors = image.getPixels();
            }
            Tunnel.start("picture", () -> {
                byte[] file = jpeg(colors, w, h);
                mc.execute(() -> offer("picture", "", file));
            });
        });
    }

    static void picture(Minecraft mc, BufferedImage image) {
        if (!problem().isEmpty()) {
            PiClient.flash(problem(), 3);
            return;
        }
        int w = image.getWidth();
        int h = image.getHeight();
        Tunnel.start("picture", () -> {
            byte[] file = jpeg(image.getRGB(0, 0, w, h, null, 0, w), w, h);
            mc.execute(() -> offer("picture", "", file));
        });
    }

    /** Without the name of your world and where in it the place is. */
    static void place(Minecraft mc, String file) {
        if (!problem().isEmpty()) {
            PiClient.flash(problem(), 3);
            return;
        }
        Tunnel.start("place", () -> {
            Path copy = Files.createTempFile("pi-client", Scene.ENDING);
            try {
                Place3d place = Place3d.read(Scene.FOLDER.resolve(Path.of(file).getFileName()));
                place.home = null;
                place.write(copy);
                byte[] data = Files.readAllBytes(copy);
                mc.execute(() -> offer("place", file.substring(0, file.length() - Scene.ENDING.length()), data));
            } catch (IOException | RuntimeException e) {
                LOG.warn("Could not share the place {}", file, e);
                mc.execute(() -> Friends.notice("That place can't be read"));
            } finally {
                Files.deleteIfExists(copy);
            }
        });
    }

    /** One of your clips or screenshots, for the party or by a link. */
    static void file(Minecraft mc, Path from, boolean clip, boolean party) {
        String name = from.getFileName().toString();
        Tunnel.start("file", () -> {
            try {
                byte[] data;
                if (clip) {
                    data = Files.size(from) > MOST_CLIP ? new byte[MOST_CLIP + 1] : Files.readAllBytes(from);
                } else {
                    BufferedImage image = ImageIO.read(from.toFile());
                    data = jpeg(image.getRGB(0, 0, image.getWidth(), image.getHeight(), null, 0, image.getWidth()), image.getWidth(), image.getHeight());
                }
                mc.execute(() -> offer(clip ? "clip" : "picture", name, data, !party));
            } catch (IOException | RuntimeException e) {
                LOG.warn("Could not share {}", name, e);
                mc.execute(() -> Friends.notice("It can't be read"));
            }
        });
    }

    private static void offer(String what, String name, byte[] file) {
        offer(what, name, file, false);
    }

    private static void offer(String what, String name, byte[] file, boolean link) {
        if (file.length > (what.equals("clip") ? MOST_CLIP : MOST)) {
            Friends.notice("That is too big to share");
            return;
        }
        long now = System.nanoTime();
        MINE.removeIf(w -> now - w.since > PATIENCE);
        MINE.add(new Waiting(file, now));
        Friends.send("gift", "what", what, "name", name, "size", file.length, "link", link);
    }

    /** The server takes it. It says the size, since it may have refused an earlier one. */
    static void give(int size, String ticket) {
        Waiting found = MINE.stream().filter(w -> w.file.length == size).findFirst().orElse(null);
        if (found == null) {
            return;
        }
        MINE.remove(found);
        Tunnel.start("gift", () -> {
            try (Wire wire = Wire.open(Friends.SERVER + "/gift")) {
                wire.send(ticket);
                for (int at = 0; at < found.file.length; at += 1 << 15) {
                    byte[] piece = java.util.Arrays.copyOfRange(found.file, at, Math.min(found.file.length, at + (1 << 15)));
                    wire.send(piece, piece.length);
                }
                wire.receive(); // it ends by itself
            }
        });
    }

    static Gift read(JsonObject message) {
        return new Gift(message.get("id").getAsString(), message.get("what").getAsString(), message.get("name").getAsString(), message.get("owner").getAsString());
    }

    /** From the chat. back: where the picture goes back to. */
    static void open(Gift gift, Screen from) {
        if (gift.what.equals("clip")) {
            String page = Clips.page(gift.id);
            if (!page.isEmpty()) {
                LOG.info("Friends: opens a clip");
                Compat.openPage(page);
                Friends.notice("It opens in your browser");
            }
            return;
        }
        asked = gift;
        back = from;
        Friends.notice("Getting it…");
        Friends.send("gift_get", "id", gift.id);
    }

    static void take(Minecraft mc, String id, String ticket) {
        Gift gift = asked;
        if (gift == null || !gift.id.equals(id)) {
            return;
        }
        asked = null;
        Tunnel.start("gift", () -> {
            try {
                byte[] file = fetch(ticket);
                if (gift.what.equals("place")) {
                    keep(mc, gift, file);
                } else {
                    BufferedImage image = picture(file);
                    mc.execute(() -> Compat.setScreen(mc, new GiftScreen(back, gift, image)));
                }
            } catch (IOException | RuntimeException e) {
                LOG.info("Friends: could not open what {} shared: {}", gift.owner, e.toString());
                mc.execute(() -> Friends.notice("It could not be opened"));
            }
        });
    }

    private static byte[] fetch(String ticket) throws IOException, InterruptedException {
        try (Wire wire = Wire.open(Friends.SERVER + "/gift")) {
            wire.send(ticket);
            int size = wire.receive() instanceof String text && text.matches("\\d{1,8}") ? Integer.parseInt(text) : 0;
            if (size < 1 || size > MOST) {
                throw new IOException("A file of " + size + " bytes");
            }
            ByteArrayOutputStream file = new ByteArrayOutputStream(size);
            while (file.size() < size) {
                if (wire.receive() instanceof ByteBuffer piece) {
                    file.write(piece.array(), piece.arrayOffset(), piece.remaining());
                }
            }
            if (file.size() != size) {
                throw new IOException("Too much came");
            }
            return file.toByteArray();
        }
    }

    /** Looks at all of it before it gets into the folder. */
    private static void keep(Minecraft mc, Gift gift, byte[] file) throws IOException {
        Path copy = Files.createTempFile("pi-client", Scene.ENDING);
        try {
            Files.write(copy, file);
            Place3d place = Place3d.read(copy);
            place.home = null; // or it could say that it is one of your own worlds
            String wanted = name(gift.name) + " by " + name(gift.owner);
            String name = wanted + Scene.ENDING;
            for (int i = 2; Files.exists(Scene.FOLDER.resolve(name)); i++) {
                name = wanted + " " + i + Scene.ENDING;
            }
            place.write(Scene.FOLDER.resolve(name));
            String saved = name;
            LOG.info("Friends: saved a place of {} blocks", place.w * place.h * place.d);
            mc.execute(() -> {
                Scene.choose(saved);
                Friends.notice("It is behind your title screen now. Change it there with Place");
            });
        } finally {
            Files.deleteIfExists(copy);
        }
    }

    /** One that is fine for a file on every system. */
    static String name(String text) {
        String plain = text.replaceAll("[^A-Za-z0-9 _-]", "").strip();
        return plain.isEmpty() ? "Place" : plain.substring(0, Math.min(40, plain.length())).strip();
    }

    // Pictures

    static byte[] jpeg(int[] colors, int w, int h) throws IOException {
        BufferedImage image = new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB);
        image.setRGB(0, 0, w, h, colors, 0, w);
        double part = Math.min(1, Math.min(WIDEST / (double) w, TALLEST / (double) h));
        image = part < 1 ? fit(image, Math.max(1, (int) (w * part)), Math.max(1, (int) (h * part))) : image;
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        ImageWriter writer = ImageIO.getImageWritersByFormatName("jpeg").next();
        ImageWriteParam how = writer.getDefaultWriteParam();
        how.setCompressionMode(ImageWriteParam.MODE_EXPLICIT);
        how.setCompressionQuality(0.88f);
        try (MemoryCacheImageOutputStream stream = new MemoryCacheImageOutputStream(out)) {
            writer.setOutput(stream);
            writer.write(null, new IIOImage(image, null, null), how);
        } finally {
            writer.dispose();
        }
        return out.toByteArray();
    }

    /** The size is checked before anything is unpacked, since it comes from someone else. */
    static BufferedImage picture(byte[] file) throws IOException {
        ImageReader reader = ImageIO.getImageReadersByFormatName("jpeg").next();
        try (MemoryCacheImageInputStream stream = new MemoryCacheImageInputStream(new ByteArrayInputStream(file))) {
            reader.setInput(stream, true, true);
            if (reader.getWidth(0) > WIDEST || reader.getHeight(0) > TALLEST) {
                throw new IOException("Too big");
            }
            return reader.read(0);
        } finally {
            reader.dispose();
        }
    }

    static BufferedImage fit(BufferedImage image, int w, int h) {
        BufferedImage small = new BufferedImage(w, h, BufferedImage.TYPE_INT_RGB);
        Graphics2D g = small.createGraphics();
        g.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BILINEAR);
        g.drawImage(image, 0, 0, w, h, null);
        g.dispose();
        return small;
    }

    /** told: what to tell the player, on the main thread. */
    static void save(Minecraft mc, BufferedImage image, String from, Consumer<String> told) {
        Path folder = mc.gameDirectory.toPath().resolve("screenshots");
        Tunnel.start("picture", () -> {
            String say = "Saved with your screenshots";
            try {
                Files.createDirectories(folder);
                String name = (from.equals("title-screen") ? "party-" : "from-" + name(from) + "-") + java.time.LocalDateTime.now().format(java.time.format.DateTimeFormatter.ofPattern("yyyy-MM-dd_HH.mm.ss"));
                ImageIO.write(image, "png", folder.resolve(name + ".png").toFile());
            } catch (IOException e) {
                LOG.warn("Could not save a picture", e);
                say = "It could not be saved";
            }
            String line = say;
            mc.execute(() -> told.accept(line));
        });
    }
}
