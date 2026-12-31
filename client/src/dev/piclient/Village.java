package dev.piclient;

import java.io.IOException;
import java.io.InputStream;
import java.util.List;
import java.util.Random;
import net.minecraft.client.Minecraft;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtAccounter;
import net.minecraft.nbt.NbtIo;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.Rotation;
import net.minecraft.world.level.block.state.BlockState;

/** The place behind the title screen when you didn't choose another: a village in a valley, made of the game's own houses. */
final class Village {
    private static final String HOUSES = "/data/minecraft/structure/village/plains/";
    private static final int GROUND = 14; // the highest block of flat land
    private static final int MIDDLE_X = 64;
    private static final int MIDDLE_Z = 40;

    private static final BlockState AIR = Blocks.AIR.defaultBlockState();
    private static final BlockState GRASS = Place3d.state("minecraft:grass_block");
    private static final BlockState DIRT = Place3d.state("minecraft:dirt");
    private static final BlockState STONE = Place3d.state("minecraft:stone");
    private static final BlockState PATH = Place3d.state("minecraft:dirt_path");
    private static final BlockState WATER = Place3d.state("minecraft:water");
    private static final BlockState SAND = Place3d.state("minecraft:sand");
    private static final String[] PLANTS = {"short_grass", "short_grass", "short_grass", "short_grass", "short_grass", "fern", "poppy", "dandelion", "cornflower", "oxeye_daisy", "azure_bluet"};

    private final Place3d place = new Place3d(128, 56, 112);
    private final boolean[] taken = new boolean[128 * 112]; // no trees or flowers here
    private final Random random = new Random(26);

    private Village() {}

    static Place3d build() {
        return new Village().make();
    }

    private Place3d make() {
        for (int x = 0; x < place.w; x++) {
            for (int z = 0; z < place.d; z++) {
                int top = height(x, z);
                for (int y = 0; y <= top; y++) {
                    place.set(x, y, z, y == top ? GRASS : y > top - 4 ? DIRT : STONE);
                }
            }
        }
        pond(88, 14, 5.5);
        for (int z = 0; z < 74; z++) {
            path(street(z), z, 1);
        }
        for (int x = 40; x < 92; x++) {
            path(x, 38 + (int) Math.round(Math.sin(x * 0.13)), 1);
        }
        int found = 0;
        found += put("town_centers/plains_fountain_01", 60, 34, Rotation.NONE);
        // Doors look to the left while nothing is turned. Left and right are as on the map, so the camera sees them the other way round
        found += put("houses/plains_small_house_3", 70, 13, Rotation.NONE);
        found += put("houses/plains_medium_house_1", 71, 22, Rotation.NONE);
        found += put("houses/plains_temple_4", 72, 43, Rotation.NONE);
        found += put("houses/plains_big_house_1", 71, 53, Rotation.NONE);
        found += put("houses/plains_butcher_shop_1", 48, 15, Rotation.CLOCKWISE_180);
        found += put("houses/plains_small_house_5", 50, 28, Rotation.CLOCKWISE_180);
        found += put("houses/plains_weaponsmith_1", 48, 42, Rotation.CLOCKWISE_180);
        found += put("houses/plains_small_house_8", 49, 55, Rotation.CLOCKWISE_180);
        found += put("houses/plains_library_1", 56, 74, Rotation.CLOCKWISE_90);
        found += put("houses/plains_large_farm_1", 86, 24, Rotation.NONE);
        found += put("houses/plains_small_farm_1", 36, 28, Rotation.CLOCKWISE_180);
        found += put("houses/plains_stable_1", 86, 41, Rotation.NONE);
        found += put("houses/plains_fletcher_house_1", 34, 42, Rotation.CLOCKWISE_180);
        for (int[] at : new int[][] {{67, 20}, {60, 31}, {67, 50}, {59, 63}, {44, 36}, {80, 41}}) {
            put("plains_lamp_1", at[0] - 1, at[1] - 1, Rotation.NONE);
        }
        if (found < 8) {
            throw new IllegalStateException("Only " + found + " of the houses of the village are there");
        }
        for (int[] at : new int[][] {{56, 19}, {82, 20}, {90, 8}, {41, 12}, {33, 20}, {94, 33}, {82, 62}, {40, 66}, {70, 71}}) {
            tree(at[0], at[1], at[0] % 3 == 0);
        }
        for (int i = 0; i < 1500; i++) {
            int x = random.nextInt(place.w - 6) + 3;
            int z = random.nextInt(place.d - 6) + 3;
            if (height(x, z) > GROUND + 1 && random.nextInt(3) == 0) {
                tree(x, z, random.nextInt(4) == 0);
            }
        }
        for (int i = 0; i < 4200; i++) {
            int x = random.nextInt(place.w);
            int z = random.nextInt(place.d);
            int y = height(x, z);
            if (!taken[z * place.w + x] && y + 1 < place.h && place.get(x, y, z) == GRASS && place.get(x, y + 1, z).isAir()) {
                place.set(x, y + 1, z, Place3d.state("minecraft:" + PLANTS[random.nextInt(PLANTS.length)]));
            }
        }
        place.x = street(7) + 0.5;
        place.y = GROUND + 15 / 16.0; // a path is a bit lower than grass
        place.z = 7.5;
        place.shine();
        return place;
    }

    private static int street(int z) {
        return MIDDLE_X + (int) Math.round(Math.sin(z * 0.09) * 1.4);
    }

    /** Flat in the middle, with hills all around so that nobody sees where it ends. */
    private static int height(int x, int z) {
        double far = Math.hypot((x - MIDDLE_X) * 0.95, Math.max(0, z - MIDDLE_Z));
        double much = Math.clamp((far - 38) / 26, 0, 1);
        much = much * much * (3 - 2 * much);
        double waves = Math.sin(x * 0.11 + 1.3) * Math.cos(z * 0.09) + 0.6 * Math.sin(x * 0.05 - z * 0.07) + 0.3 * Math.sin(x * 0.23 + z * 0.19);
        return GROUND + (int) Math.round(much * (11 + 5 * waves));
    }

    private void take(int x, int z) {
        if (x >= 0 && z >= 0 && x < place.w && z < place.d) {
            taken[z * place.w + x] = true;
        }
    }

    private void path(int x, int z, int half) {
        for (int i = -half; i <= half; i++) {
            int y = height(x + i, z);
            place.set(x + i, y, z, PATH);
            place.set(x + i, y, z + 1, PATH);
            take(x + i, z);
            take(x + i, z + 1);
        }
    }

    private void pond(int cx, int cz, double size) {
        for (int x = cx - 9; x <= cx + 9; x++) {
            for (int z = cz - 9; z <= cz + 9; z++) {
                double far = Math.hypot(x - cx, (z - cz) * 1.2) + Math.sin(x * 0.9 + z * 0.6) * 0.7;
                if (far < size + 1.5) {
                    boolean wet = far < size;
                    place.set(x, GROUND, z, wet ? WATER : random.nextInt(3) == 0 ? GRASS : SAND);
                    place.set(x, GROUND - 1, z, wet && far < size - 1.5 ? WATER : SAND);
                    place.set(x, GROUND - 2, z, SAND);
                    take(x, z);
                }
            }
        }
    }

    private void tree(int x, int z, boolean birch) {
        for (int i = -1; i <= 1; i++) {
            for (int j = -1; j <= 1; j++) {
                int at = (z + j) * place.w + x + i;
                if (at < 0 || at >= taken.length || taken[at]) {
                    return;
                }
            }
        }
        int y = height(x, z);
        int tall = 4 + random.nextInt(3);
        if (y + tall + 2 >= place.h || !place.get(x, y + tall, z).isAir()) {
            return;
        }
        BlockState wood = Place3d.state(birch ? "minecraft:birch_log" : "minecraft:oak_log");
        BlockState leaves = Place3d.state(birch ? "minecraft:birch_leaves[persistent=true]" : "minecraft:oak_leaves[persistent=true]");
        for (int up = tall - 2; up <= tall + 1; up++) {
            int wide = up < tall ? 2 : 1;
            for (int i = -wide; i <= wide; i++) {
                for (int j = -wide; j <= wide; j++) {
                    boolean corner = Math.abs(i) == wide && Math.abs(j) == wide;
                    if (corner && (up == tall + 1 || random.nextBoolean())) {
                        continue;
                    }
                    if (place.has(x + i, y + up, z + j) && place.get(x + i, y + up, z + j).isAir()) {
                        place.set(x + i, y + up, z + j, leaves);
                    }
                }
            }
        }
        for (int up = 1; up <= tall; up++) {
            place.set(x, y + up, z, wood);
        }
        place.set(x, y, z, DIRT);
        for (int i = -2; i <= 2; i++) {
            for (int j = -2; j <= 2; j++) {
                take(x + i, z + j);
            }
        }
    }

    /** Puts a building of the game here. x and z: its corner on the map after it was turned. Returns how many there were: 1, or 0. */
    private int put(String name, int x0, int z0, Rotation turn) {
        CompoundTag all;
        try (InputStream in = Minecraft.class.getResourceAsStream(HOUSES + name + ".nbt")) {
            if (in == null) {
                return 0;
            }
            all = NbtIo.readCompressed(in, NbtAccounter.create(16L << 20));
        } catch (IOException e) {
            return 0;
        }
        ListTag size = all.getListOrEmpty("size");
        int w = size.getIntOr(0, 0);
        int d = size.getIntOr(2, 0);
        List<BlockState> palette = all.getListOrEmpty("palette").compoundStream().map(Village::read).toList();
        ListTag blocks = all.getListOrEmpty("blocks");
        // The block where a street would begin is as high as the street
        int street = 0;
        for (int i = 0; i < blocks.size(); i++) {
            CompoundTag block = blocks.getCompoundOrEmpty(i);
            String joint = block.getCompoundOrEmpty("nbt").getStringOr("name", "");
            if (joint.equals("minecraft:building_entrance") || joint.equals("minecraft:street")) {
                street = block.getListOrEmpty("pos").getIntOr(1, 0);
                break;
            }
        }
        if (name.endsWith("lamp_1")) {
            street = -1; // stands on the ground
        }
        for (int i = 0; i < blocks.size(); i++) {
            CompoundTag block = blocks.getCompoundOrEmpty(i);
            ListTag pos = block.getListOrEmpty("pos");
            BlockState state = palette.get(block.getIntOr("state", 0));
            if (state.getBlock() == Blocks.JIGSAW) {
                state = Place3d.state(block.getCompoundOrEmpty("nbt").getStringOr("final_state", "minecraft:air"));
            }
            int px = pos.getIntOr(0, 0);
            int py = pos.getIntOr(1, 0);
            int pz = pos.getIntOr(2, 0);
            int x = x0 + switch (turn) {
                case CLOCKWISE_90 -> d - 1 - pz;
                case CLOCKWISE_180 -> w - 1 - px;
                case COUNTERCLOCKWISE_90 -> pz;
                default -> px;
            };
            int z = z0 + switch (turn) {
                case CLOCKWISE_90 -> px;
                case CLOCKWISE_180 -> d - 1 - pz;
                case COUNTERCLOCKWISE_90 -> w - 1 - px;
                default -> pz;
            };
            int y = GROUND - street + py;
            if (state.getBlock() == Blocks.STRUCTURE_VOID || state.isAir() && y <= GROUND) {
                continue; // the ground stays
            }
            place.set(x, y, z, state.isAir() ? AIR : state.rotate(turn));
            take(x, z);
        }
        return 1;
    }

    /** 26 calls the two parts something else than 1.21.11. */
    private static BlockState read(CompoundTag tag) {
        BlockState state = Place3d.state(tag.getStringOr("id", tag.getStringOr("Name", "minecraft:air")));
        CompoundTag more = tag.getCompoundOrEmpty("properties");
        more = more.isEmpty() ? tag.getCompoundOrEmpty("Properties") : more;
        for (String key : more.keySet()) {
            state = Place3d.with(state, key, more.getStringOr(key, ""));
        }
        return state;
    }
}
