package dev.piclient;

import java.io.IOException;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.BiomeColors;
import net.minecraft.core.BlockPos;
import net.minecraft.tags.BlockTags;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.LightLayer;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;

/** Saves the blocks in front of you for the title screen. A little in each tick, so that the game goes on. */
public final class Capture {
    private static final int WIDE = 128;
    private static final int TALL = 72;
    private static final int BELOW = 30;
    private static final int AHEAD = 40; // the middle of the box, seen from you
    private static final long PART = 6_000_000; // nanoseconds in each tick
    private static final DateTimeFormatter NAME = DateTimeFormatter.ofPattern("yyyy-MM-dd HH.mm.ss");

    private static Place3d place;
    private static ClientLevel level;
    private static int fromX, fromY, fromZ;
    private static int column;
    private static volatile String state = "";

    private Capture() {}

    /** What the button says. */
    public static String label() {
        return place != null ? "Saving " + column * 100 / (WIDE * WIDE) + "%" : state.isEmpty() ? "Capture for title" : state;
    }

    public static void start(Minecraft mc) {
        if (place != null || mc.player == null || mc.level == null) {
            return;
        }
        level = mc.level;
        Place3d made = new Place3d(WIDE, TALL, WIDE);
        double yaw = Math.toRadians(mc.player.getYRot());
        double feet = ground(mc);
        fromX = (int) Math.floor(mc.player.getX() - Math.sin(yaw) * AHEAD) - WIDE / 2;
        fromZ = (int) Math.floor(mc.player.getZ() + Math.cos(yaw) * AHEAD) - WIDE / 2;
        fromY = (int) Math.floor(feet) - BELOW;
        made.x = mc.player.getX() - fromX;
        made.y = feet - fromY;
        made.z = mc.player.getZ() - fromZ;
        made.yaw = mc.player.getYRot();
        made.time = (int) Math.floorMod(Compat.dayTime(mc), 24000L);
        made.sky = level.dimension() == Level.NETHER ? Place3d.Sky.NETHER : level.dimension() == Level.END ? Place3d.Sky.END : Place3d.Sky.OPEN;
        made.biome = level.getBiome(mc.player.blockPosition()).unwrapKey().map(key -> key.identifier().toString()).orElse("");
        if (mc.getSingleplayerServer() != null) {
            made.home = new Place3d.Home(Places.folder(mc.getSingleplayerServer()), level.dimension().identifier().toString(), mc.player.getX(), feet, mc.player.getZ(),
                    mc.player.getYRot());
        }
        column = 0;
        state = "";
        place = made;
    }

    /** Whoever flies stands on what is below. */
    private static double ground(Minecraft mc) {
        double y = mc.player.getY();
        if (mc.player.onGround()) {
            return y;
        }
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        for (int down = 0; down < 24; down++) {
            pos.set(mc.player.getX(), y - down, mc.player.getZ());
            if (mc.level.getBlockState(pos).isSolidRender()) {
                return pos.getY() + 1;
            }
        }
        return y;
    }

    static void tick(Minecraft mc) {
        if (place == null) {
            return;
        }
        if (mc.level != level) {
            place = null;
            level = null;
            state = "";
            return;
        }
        long end = System.nanoTime() + PART;
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        while (column < WIDE * WIDE && System.nanoTime() < end) {
            int x = column % WIDE;
            int z = column / WIDE;
            for (int y = 0; y < TALL; y++) {
                pos.set(fromX + x, fromY + y, fromZ + z);
                BlockState block = level.getBlockState(pos);
                int at = place.at(x, y, z);
                if (!block.isAir()) {
                    place.blocks[at] = place.number(block);
                    if (block.isSolidRender() && !block.is(BlockTags.LEAVES) && block.getBlock() != Blocks.GRASS_BLOCK) {
                        continue; // no light in it, and hardly ever a color
                    }
                    int color = Mesh3d.water(block.getFluidState())
                            ? BiomeColors.getAverageWaterColor(level, pos) : SceneGl.tint(block, level, pos);
                    if (color != -1) {
                        place.tint[at] = place.tint(color);
                    }
                }
                place.light[at] = (byte) (level.getBrightness(LightLayer.SKY, pos) << 4 | level.getBrightness(LightLayer.BLOCK, pos));
            }
            column++;
        }
        if (column == WIDE * WIDE) {
            save(place);
            place = null;
            level = null;
        }
    }

    private static void save(Place3d done) {
        String name = LocalDateTime.now().format(NAME) + Scene.ENDING;
        Path file = Scene.FOLDER.resolve(name);
        state = "Saving...";
        Thread thread = new Thread(() -> {
            try {
                done.write(file);
                Minecraft.getInstance().execute(() -> {
                    Scene.choose(name);
                    state = "Captured!";
                    PiClient.flash("This place is on your title screen now", 4);
                });
                Lobby.LOG.info("Captured a place with {} kinds of blocks", done.palette.size());
            } catch (IOException | RuntimeException e) {
                state = "Capture failed";
                Lobby.LOG.warn("Could not save the place for the title screen", e);
            }
        }, "Pi Client capture");
        thread.setDaemon(true);
        thread.start();
    }
}
