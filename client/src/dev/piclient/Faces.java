package dev.piclient;

import com.mojang.blaze3d.platform.NativeImage;
import java.io.IOException;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import net.minecraft.client.Minecraft;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.player.PlayerSkin;

/** Whose face moves right now, and how. */
public final class Faces {
    /** The front of the head and of the hat, 0xAARRGGBB. Skins arrive on other threads. */
    private static final Map<Identifier, int[][]> PIXELS = new ConcurrentHashMap<>();
    private static final Map<Identifier, Face> FOUND = new HashMap<>();
    private static final Map<String, Face> MADE = new HashMap<>();
    private static final Map<UUID, Face.Mood> MOODS = new HashMap<>();

    private Faces() {}

    /** A skin that was just loaded, before it goes to the graphics card. */
    public static void loaded(Identifier texture, NativeImage image) {
        if (image.getWidth() != 64 || image.getHeight() != 64) {
            return;
        }
        int[][] pixels = new int[2][64];
        for (int i = 0; i < 64; i++) {
            pixels[0][i] = image.getPixel(8 + i % 8, 8 + i / 8);
            pixels[1][i] = image.getPixel(40 + i % 8, 8 + i / 8);
        }
        PIXELS.put(texture, pixels);
    }

    /** null: this skin is not made of 64x64 pixels. */
    static int[][] pixels(PlayerSkin skin) {
        Identifier texture = skin.body().texturePath();
        int[][] pixels = PIXELS.get(texture);
        if (pixels == null) { // one of those that come with the game
            try (InputStream in = Minecraft.getInstance().getResourceManager().open(texture); NativeImage image = NativeImage.read(in)) {
                loaded(texture, image);
            } catch (IOException | RuntimeException e) {
                // Then without
            }
            pixels = PIXELS.computeIfAbsent(texture, t -> new int[0][]);
        }
        return pixels.length == 0 ? null : pixels;
    }

    /** What you see from the front, hat included. */
    static int[] seen(int[][] pixels) {
        int[] seen = new int[64];
        for (int i = 0; i < 64; i++) {
            seen[i] = (pixels[1][i] >>> 24 > 128 ? pixels[1][i] : pixels[0][i]) & 0xFFFFFF;
        }
        return seen;
    }

    static Face found(PlayerSkin skin, int[][] pixels) {
        return FOUND.computeIfAbsent(skin.body().texturePath(), t -> Face.find(seen(pixels)));
    }

    /** The face someone made for themselves, or null. */
    private static Face made(UUID id) {
        String text = Emotes.isMe(id) ? Settings.face : Friends.face(id);
        if (text.isEmpty()) {
            return null;
        }
        if (MADE.size() > 200) {
            MADE.clear();
        }
        return MADE.computeIfAbsent(text, Face::read);
    }

    /** Only for players in your call, whose voices you can hear. */
    public static Face.Look look(UUID id, PlayerSkin skin) {
        return Feature.FACES.on() && Call.active() && Call.member(id) != null ? look(id, skin, Call.loud(id)) : null;
    }

    static Face.Look look(UUID id, PlayerSkin skin, double loud) {
        Face made = made(id);
        return look(id, skin, made, loud);
    }

    static Face.Look look(UUID id, PlayerSkin skin, Face made, double loud) {
        int[][] pixels = pixels(skin);
        if (pixels == null) {
            return null;
        }
        return MOODS.computeIfAbsent(id, i -> new Face.Mood(i.hashCode()))
                .look(made != null ? made : found(skin, pixels), pixels[0], pixels[1], loud, System.nanoTime() / 1e9);
    }
}
