package dev.piclient;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import net.minecraft.core.registries.BuiltInRegistries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.nbt.ListTag;
import net.minecraft.nbt.NbtAccounter;
import net.minecraft.nbt.NbtIo;
import net.minecraft.nbt.StringTag;
import net.minecraft.resources.Identifier;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.Blocks;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.block.state.properties.Property;

/** A box full of blocks with their light, and where in it the player of the title screen stands. */
final class Place3d {
    static final int MOST_BLOCKS = 4_000_000;

    final int w;
    final int h;
    final int d;
    /** Numbers of {@link #palette}. */
    final short[] blocks;
    /** Light of the sky in the upper half, of blocks in the lower. */
    final byte[] light;
    /** Numbers of {@link #tints}, for grass, leaves and water. 0: the usual color. */
    final byte[] tint;
    final List<BlockState> palette = new ArrayList<>();
    final List<Integer> tints = new ArrayList<>();
    private final Map<BlockState, Short> numbers = new HashMap<>();
    /** The feet. */
    double x, y, z;
    /** Where the camera looks, in degrees. 0 is along z, as in the game. */
    double yaw;
    /** Of a day with 24000. */
    int time = 5000;
    Sky sky = Sky.OPEN;
    /** Where you stood. Empty: not known. */
    String biome = "";

    enum Sky { OPEN, NETHER, END }

    /** The own world this was captured in, and the feet in there. */
    record Home(String world, String dimension, double x, double y, double z, float yaw) {}

    /** Null: captured on a server, or before this was saved. {@link MiniWorld} makes a world for it then. */
    Home home;

    /** Only what is known about it, without its blocks. */
    Place3d small() {
        Place3d small = new Place3d(1, 1, 1);
        small.x = x;
        small.y = y;
        small.z = z;
        small.yaw = yaw;
        small.time = time;
        small.sky = sky;
        small.home = home;
        return small;
    }

    Place3d(int w, int h, int d) {
        if (w < 1 || h < 1 || d < 1 || (long) w * h * d > MOST_BLOCKS) {
            throw new IllegalArgumentException("A place of " + w + "x" + h + "x" + d);
        }
        this.w = w;
        this.h = h;
        this.d = d;
        blocks = new short[w * h * d];
        light = new byte[blocks.length];
        tint = new byte[blocks.length];
        number(Blocks.AIR.defaultBlockState());
        tints.add(-1);
    }

    boolean has(int x, int y, int z) {
        return x >= 0 && y >= 0 && z >= 0 && x < w && y < h && z < d;
    }

    int at(int x, int y, int z) {
        return (y * d + z) * w + x;
    }

    BlockState get(int x, int y, int z) {
        return palette.get(blocks[at(x, y, z)]);
    }

    void set(int x, int y, int z, BlockState state) {
        if (has(x, y, z)) {
            blocks[at(x, y, z)] = number(state);
        }
    }

    short number(BlockState state) {
        Short known = numbers.get(state);
        if (known == null) {
            if (palette.size() == Short.MAX_VALUE) {
                return 0;
            }
            numbers.put(state, known = (short) palette.size());
            palette.add(state);
        }
        return known;
    }

    /** One of at most 255 colors, so nearly the same ones share a number. */
    byte tint(int color) {
        int rough = color & 0xF8F8F8;
        int found = tints.indexOf(rough);
        if (found < 0) {
            if (tints.size() == 255) {
                return 0;
            }
            found = tints.size();
            tints.add(rough);
        }
        return (byte) found;
    }

    /** For places that were never in a game. Fills everything with light from above and from lamps. */
    void shine() {
        int[] queue = new int[blocks.length];
        boolean[] solid = new boolean[palette.size()];
        for (int i = 0; i < solid.length; i++) {
            solid[i] = palette.get(i).isSolidRender();
        }
        for (int shift = 4; shift >= 0; shift -= 4) {
            int end = 0;
            if (shift == 4) {
                for (int column = 0; column < w * d; column++) {
                    for (int y = h - 1; y >= 0; y--) {
                        int i = y * d * w + column;
                        if (solid[blocks[i]]) {
                            break;
                        }
                        light[i] |= (byte) (15 << 4);
                        queue[end++] = i;
                    }
                }
            } else {
                for (int i = 0; i < blocks.length; i++) {
                    int shines = palette.get(blocks[i]).getLightEmission();
                    if (shines > 0) {
                        light[i] |= (byte) shines;
                        queue[end++] = i;
                    }
                }
            }
            // Brightest first is not needed: each place can be visited again when more light arrives
            java.util.ArrayDeque<Integer> again = new java.util.ArrayDeque<>();
            for (int n = 0; n < end || !again.isEmpty();) {
                int i = n < end ? queue[n++] : again.poll();
                int bright = (light[i] >> shift & 15) - 1;
                if (bright <= 0) {
                    continue;
                }
                int x = i % w;
                int z = i / w % d;
                int y = i / (w * d);
                for (int side = 0; side < 6; side++) {
                    int nx = x + (side == 0 ? 1 : side == 1 ? -1 : 0);
                    int ny = y + (side == 2 ? 1 : side == 3 ? -1 : 0);
                    int nz = z + (side == 4 ? 1 : side == 5 ? -1 : 0);
                    if (!has(nx, ny, nz)) {
                        continue;
                    }
                    int to = at(nx, ny, nz);
                    if (!solid[blocks[to]] && (light[to] >> shift & 15) < bright) {
                        light[to] = (byte) (light[to] & ~(15 << shift) | bright << shift);
                        again.add(to);
                    }
                }
            }
        }
    }

    // Files

    void write(Path file) throws IOException {
        CompoundTag all = new CompoundTag();
        all.putInt("w", w);
        all.putInt("h", h);
        all.putInt("d", d);
        all.putInt("time", time);
        all.putString("sky", sky.name());
        all.putString("biome", biome);
        all.putIntArray("spot", new int[] {(int) Math.round(x * 100), (int) Math.round(y * 100), (int) Math.round(z * 100), (int) Math.round(yaw * 100)});
        if (home != null) {
            all.putString("world", home.world);
            all.putString("dimension", home.dimension);
            all.putDouble("x", home.x);
            all.putDouble("y", home.y);
            all.putDouble("z", home.z);
        }
        ListTag names = new ListTag();
        palette.forEach(state -> names.add(StringTag.valueOf(name(state))));
        all.put("palette", names);
        all.putIntArray("tints", tints.stream().mapToInt(i -> i).toArray());
        byte[] low = new byte[blocks.length];
        byte[] high = new byte[blocks.length];
        for (int i = 0; i < blocks.length; i++) {
            low[i] = (byte) blocks[i];
            high[i] = (byte) (blocks[i] >> 8);
        }
        all.putByteArray("blocks", low);
        all.putByteArray("more", high);
        all.putByteArray("light", light);
        all.putByteArray("tint", tint);
        Files.createDirectories(file.getParent());
        Path part = file.resolveSibling(file.getFileName() + ".part");
        NbtIo.writeCompressed(all, part);
        Files.move(part, file, StandardCopyOption.REPLACE_EXISTING);
    }

    /** Blocks that this version of the game doesn't know become air. */
    static Place3d read(Path file) throws IOException {
        CompoundTag all = NbtIo.readCompressed(file, NbtAccounter.create(64L << 20));
        try {
            Place3d place = new Place3d(all.getIntOr("w", 0), all.getIntOr("h", 0), all.getIntOr("d", 0));
            ListTag names = all.getListOrEmpty("palette");
            short[] to = new short[Math.max(1, names.size())];
            for (int i = 0; i < names.size(); i++) {
                to[i] = place.number(state(names.getString(i).orElse("")));
            }
            byte[] low = part(all, "blocks", place.blocks.length);
            byte[] high = part(all, "more", place.blocks.length);
            for (int i = 0; i < low.length; i++) {
                int number = low[i] & 255 | (high[i] & 255) << 8;
                place.blocks[i] = number < to.length ? to[number] : 0;
            }
            System.arraycopy(part(all, "light", low.length), 0, place.light, 0, low.length);
            System.arraycopy(part(all, "tint", low.length), 0, place.tint, 0, low.length);
            int[] tints = all.getIntArray("tints").orElse(new int[0]);
            for (int i = 1; i < Math.min(255, tints.length); i++) {
                place.tints.add(tints[i]);
            }
            int[] spot = all.getIntArray("spot").orElse(new int[0]);
            if (spot.length != 4) {
                throw new IOException("Nobody could stand there");
            }
            place.x = Math.clamp(spot[0] / 100.0, 0, place.w);
            place.y = Math.clamp(spot[1] / 100.0, 0, place.h);
            place.z = Math.clamp(spot[2] / 100.0, 0, place.d);
            place.yaw = spot[3] / 100.0;
            place.time = Math.floorMod(all.getIntOr("time", 5000), 24000);
            place.sky = Sky.valueOf(all.getStringOr("sky", "OPEN"));
            place.biome = all.getStringOr("biome", "");
            String world = all.getStringOr("world", "");
            if (!world.isEmpty()) {
                place.home = new Home(world, all.getStringOr("dimension", "minecraft:overworld"), all.getDoubleOr("x", 0), all.getDoubleOr("y", 0),
                        all.getDoubleOr("z", 0), (float) place.yaw);
            }
            return place;
        } catch (IllegalArgumentException e) {
            throw new IOException("Not a place: " + file.getFileName(), e);
        }
    }

    private static byte[] part(CompoundTag all, String name, int length) throws IOException {
        byte[] bytes = all.getByteArray(name).orElse(new byte[0]);
        if (bytes.length != length) {
            throw new IOException("Its " + name + " are cut off");
        }
        return bytes;
    }

    // Blocks as text, as in commands: minecraft:oak_stairs[facing=east,half=bottom]

    static String name(BlockState state) {
        StringBuilder text = new StringBuilder(BuiltInRegistries.BLOCK.getKey(state.getBlock()).toString());
        String more = "";
        for (Property<?> property : state.getProperties()) {
            more += (more.isEmpty() ? "" : ",") + property.getName() + "=" + value(state, property);
        }
        return more.isEmpty() ? text.toString() : text.append('[').append(more).append(']').toString();
    }

    private static <T extends Comparable<T>> String value(BlockState state, Property<T> property) {
        return property.getName(state.getValue(property));
    }

    static BlockState state(String text) {
        int more = text.indexOf('[');
        Identifier id = Identifier.tryParse(more < 0 ? text : text.substring(0, more));
        Block block = id == null ? Blocks.AIR : BuiltInRegistries.BLOCK.getValue(id);
        BlockState state = block.defaultBlockState();
        if (more > 0) {
            for (String pair : text.substring(more + 1, text.length() - 1).split(",")) {
                int is = pair.indexOf('=');
                if (is > 0) {
                    state = with(state, pair.substring(0, is), pair.substring(is + 1));
                }
            }
        }
        return state;
    }

    static BlockState with(BlockState state, String name, String value) {
        Property<?> property = state.getBlock().getStateDefinition().getProperty(name);
        return property == null ? state : with(state, property, value);
    }

    private static <T extends Comparable<T>> BlockState with(BlockState state, Property<T> property, String value) {
        return property.getValue(value).map(v -> state.setValue(property, v)).orElse(state);
    }
}
