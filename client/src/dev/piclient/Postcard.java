package dev.piclient;

import com.mojang.blaze3d.platform.NativeImage;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Arrays;
import java.util.Locale;
import net.minecraft.client.CameraType;
import net.minecraft.client.Minecraft;
import net.minecraft.client.Screenshot;
import net.minecraft.network.chat.Component;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** When you die: a picture of it from outside, with what happened and where written below. It is next to your screenshots. */
public final class Postcard {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final DateTimeFormatter FILE = DateTimeFormatter.ofPattern("yyyy-MM-dd_HH.mm.ss");
    private static final DateTimeFormatter DATE = DateTimeFormatter.ofPattern("yyyy-MM-dd");
    /** You fall over meanwhile. The button to respawn only works after a second. */
    private static final long WAIT = 850_000_000;
    private static final int PAPER = 0xFFF4EFE2;
    private static final int INK = 0xFF2C2A28;
    private static final int FADED = 0xFF7D766A;
    private static final int STAMP = 0xFFB5403A;

    record Text(String cause, String where, String date) {}

    private static Text text;
    private static long due;
    private static Object level;
    private static CameraType before;

    private Postcard() {}

    public static void died(Minecraft mc, Component message) {
        if (!Feature.POSTCARD.on() || mc.player == null || mc.level == null) {
            return;
        }
        String biome = mc.level.getBiome(mc.player.blockPosition()).unwrapKey()
                .map(key -> Component.translatable(key.identifier().toLanguageKey("biome")).getString()).orElse("");
        String where = String.format(Locale.ROOT, "%s%d %d %d, day %d", biome.isEmpty() ? "" : biome + ", ", mc.player.getBlockX(), mc.player.getBlockY(),
                mc.player.getBlockZ(), Compat.dayTime(mc) / 24000 + 1);
        text = new Text(message.getString(), where, LocalDateTime.now().format(DATE));
        level = mc.level;
        due = System.nanoTime() + (mc.player.shouldShowDeathScreen() ? WAIT : 0);
        if (!Feature.LIMP.on() && before == null && mc.options.getCameraType().isFirstPerson()) { // a ragdoll does this too
            before = mc.options.getCameraType();
            mc.options.setCameraType(CameraType.THIRD_PERSON_BACK);
        }
    }

    static void tick(Minecraft mc) {
        if (text != null && mc.level != level) {
            text = null;
        }
        if (text == null && before != null) {
            mc.options.setCameraType(before);
            before = null;
        }
        if (text == null) {
            level = null;
        }
    }

    /** The world is drawn, the menus are not. */
    static void worldDrawn(Minecraft mc) {
        if (text == null || System.nanoTime() - due < 0 || Film.filming()) {
            return;
        }
        Text now = text;
        text = null;
        Path folder = mc.gameDirectory.toPath().resolve("screenshots");
        Screenshot.takeScreenshot(Compat.mainTarget(mc), image -> {
            int w = image.getWidth();
            int h = image.getHeight();
            int[] colors;
            try (image) {
                colors = image.getPixels();
            }
            Thread.ofPlatform().daemon().name("Pi Client postcard").start(() -> save(mc, folder, colors, w, h, now));
        });
    }

    private static void save(Minecraft mc, Path folder, int[] colors, int w, int h, Text text) {
        try {
            Files.createDirectories(folder);
            Card card = make(colors, w, h, text, Letters.read(mc.getResourceManager()));
            Path file = folder.resolve("postcard-" + LocalDateTime.now().format(FILE) + ".png");
            try (NativeImage out = new NativeImage(card.w, card.h, false)) {
                for (int y = 0; y < card.h; y++) {
                    for (int x = 0; x < card.w; x++) {
                        out.setPixel(x, y, card.colors[y * card.w + x]);
                    }
                }
                out.writeToFile(file);
            }
            LOG.info("Saved a postcard: {}", file.getFileName());
            mc.execute(() -> Compat.showMessage(mc, Component.literal("Postcard saved with your screenshots")));
        } catch (IOException | RuntimeException e) {
            LOG.warn("Could not save the postcard", e);
        }
    }

    record Card(int[] colors, int w, int h) {}

    /** The picture on paper, with the text below. */
    static Card make(int[] picture, int w, int h, Text text, Letters letters) {
        int edge = Math.max(4, h / 36);
        int small = Math.max(1, h / 360);
        int big = small * 2;
        int room = w - letters.width(text.date) * small - 4 * edge;
        while (big > 1 && letters.width(text.cause) * big > room) {
            big--;
        }
        String cause = text.cause;
        while (cause.length() > 4 && letters.width(cause) * big > room) { // some names are very long
            cause = cause.substring(0, cause.offsetByCodePoints(cause.length(), cause.endsWith("...") ? -4 : -1)).stripTrailing() + "...";
        }
        int allW = w + 2 * edge;
        int allH = h + 3 * edge + 9 * big + 4 * small + 9 * small;
        int[] all = new int[allW * allH];
        Arrays.fill(all, PAPER);
        for (int y = 0; y < h; y++) {
            for (int x = 0; x < w; x++) {
                all[(y + edge) * allW + x + edge] = picture[y * w + x] | 0xFF000000;
            }
        }
        int y = h + 2 * edge;
        letters.write(all, allW, allH, cause, edge + small, y, big, INK);
        letters.write(all, allW, allH, text.where, edge + small, y + 9 * big + 4 * small, small, FADED);
        int dateW = letters.width(text.date) * small;
        int dateX = allW - edge - dateW - 4 * small;
        letters.write(all, allW, allH, text.date, dateX, y + 4 * small, small, STAMP);
        outline(all, allW, dateX - 4 * small, y, dateW + 8 * small, 15 * small, small);
        return new Card(all, allW, allH);
    }

    private static void outline(int[] all, int allW, int x, int y, int w, int h, int thick) {
        for (int j = 0; j < h; j++) {
            for (int i = 0; i < w; i++) {
                if (i < thick || j < thick || i >= w - thick || j >= h - thick) {
                    all[(y + j) * allW + x + i] = STAMP;
                }
            }
        }
    }
}
