package dev.piclient;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.stream.Stream;
import net.minecraft.client.Minecraft;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Holder;
import net.minecraft.core.HolderGetter;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.HolderSet;
import net.minecraft.core.registries.Registries;
import net.minecraft.nbt.CompoundTag;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.server.WorldStem;
import net.minecraft.server.packs.repository.PackRepository;
import net.minecraft.world.level.Level;
import net.minecraft.world.level.biome.Biome;
import net.minecraft.world.level.biome.Biomes;
import net.minecraft.world.level.block.state.BlockState;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.dimension.BuiltinDimensionTypes;
import net.minecraft.world.level.dimension.DimensionType;
import net.minecraft.world.level.dimension.LevelStem;
import net.minecraft.world.level.levelgen.FlatLevelSource;
import net.minecraft.world.level.levelgen.WorldDimensions;
import net.minecraft.world.level.levelgen.flat.FlatLevelGeneratorSettings;
import net.minecraft.world.level.storage.LevelData;
import net.minecraft.world.level.storage.LevelStorageSource;
import net.minecraft.world.level.storage.LevelStorageSource.LevelStorageAccess;

/**
 * A world that has only the blocks of a place, with nothing around them. For places from servers, the village, and whatever
 * is in none of your worlds. It is made again each time, and never in the list of worlds.
 */
public final class MiniWorld {
    private static final String SIGN = "*"; // no folder can be called like this
    private static final int BOTTOM = 32; // the lowest block, which all dimensions have
    private static final int FAR = 8192; // in the End, away from the dragon
    private static final Path FOLDER = Scene.FOLDER.resolveSibling("pi-client-mini-worlds");

    private record Filling(FlatLevelSource source, Place3d place, int x) {}

    private static volatile Filling filling;

    private MiniWorld() {}

    static boolean is(String world) {
        return world.startsWith(SIGN);
    }

    /** Where you stand in the mini world of this place. */
    static Place3d.Home home(String name, Place3d place) {
        ResourceKey<Level> dimension = place.sky == Place3d.Sky.NETHER ? Level.NETHER : place.sky == Place3d.Sky.END ? Level.END : Level.OVERWORLD;
        return new Place3d.Home(SIGN + name, dimension.identifier().toString(), place.x + from(place), place.y + BOTTOM, place.z, (float) place.yaw);
    }

    private static int from(Place3d place) {
        return place.sky == Place3d.Sky.END ? FAR : 0;
    }

    /** A folder for the next one. The former ones are deleted, unless another game is in there. */
    static LevelStorageAccess folder() throws Exception {
        Files.createDirectories(FOLDER);
        LevelStorageSource source = LevelStorageSource.createDefault(FOLDER);
        List<Path> old;
        try (Stream<Path> files = Files.list(FOLDER)) {
            old = files.filter(f -> f.getFileName().toString().startsWith("mini-") && Files.isDirectory(f)).toList();
        }
        for (Path world : old) {
            try (LevelStorageAccess access = source.validateAndCreateAccess(world.getFileName().toString())) {
                access.deleteLevel();
            } catch (Exception e) {
                Lobby.LOG.info("Lobby: an old mini world is still in use");
            }
        }
        return source.validateAndCreateAccess("mini-" + System.currentTimeMillis());
    }

    static WorldStem make(Minecraft mc, LevelStorageAccess access, PackRepository packs, Place3d place) throws Exception {
        return Compat.newWorld(mc, packs, "Mini world", all -> {
            HolderGetter<Biome> biomes = all.lookupOrThrow(Registries.BIOME);
            Identifier id = Identifier.tryParse(place.biome);
            Optional<Holder.Reference<Biome>> known = id == null ? Optional.empty() : biomes.get(ResourceKey.create(Registries.BIOME, id));
            Holder<Biome> biome = known.orElseGet(() -> biomes.getOrThrow(place.sky == Place3d.Sky.NETHER ? Biomes.NETHER_WASTES
                    : place.sky == Place3d.Sky.END ? Biomes.THE_END : Biomes.PLAINS));
            FlatLevelSource full = empty(biome);
            filling = new Filling(full, place, from(place));
            return new WorldDimensions(Map.of(
                    LevelStem.OVERWORLD, stem(all, BuiltinDimensionTypes.OVERWORLD, place.sky == Place3d.Sky.OPEN ? full : empty(biome)),
                    LevelStem.NETHER, stem(all, BuiltinDimensionTypes.NETHER, place.sky == Place3d.Sky.NETHER ? full : empty(biome)),
                    LevelStem.END, stem(all, BuiltinDimensionTypes.END, place.sky == Place3d.Sky.END ? full : empty(biome))));
        });
    }

    private static LevelStem stem(HolderLookup.Provider all, ResourceKey<DimensionType> type, FlatLevelSource source) {
        return new LevelStem(all.lookupOrThrow(Registries.DIMENSION_TYPE).getOrThrow(type), source);
    }

    /** No layers, no structures, no trees. */
    private static FlatLevelSource empty(Holder<Biome> biome) {
        return new FlatLevelSource(new FlatLevelGeneratorSettings(Optional.of(HolderSet.empty()), biome, List.of()));
    }

    /** Called for each new chunk, by the threads that make them. */
    public static ChunkAccess fill(FlatLevelSource source, ChunkAccess chunk) {
        Filling now = filling;
        if (now == null || now.source != source) {
            return chunk;
        }
        Place3d place = now.place;
        int minX = chunk.getPos().getMinBlockX();
        int minZ = chunk.getPos().getMinBlockZ();
        BlockPos.MutableBlockPos pos = new BlockPos.MutableBlockPos();
        for (int z = Math.max(0, minZ); z < Math.min(place.d, minZ + 16); z++) {
            for (int x = Math.max(0, minX - now.x); x < Math.min(place.w, minX - now.x + 16); x++) {
                for (int y = 0; y < place.h; y++) {
                    BlockState state = place.get(x, y, z);
                    if (state.isAir()) {
                        continue;
                    }
                    pos.set(x + now.x, y + BOTTOM, z);
                    chunk.setBlockState(pos, state, 0);
                    if (state.hasBlockEntity()) { // as the game's own structures do it: an empty chest, a blank sign
                        CompoundTag later = new CompoundTag();
                        later.putInt("x", pos.getX());
                        later.putInt("y", pos.getY());
                        later.putInt("z", pos.getZ());
                        later.putString("id", "DUMMY");
                        chunk.setBlockEntityNbt(later);
                    }
                }
            }
        }
        return chunk;
    }

    /** On the server's thread, before someone is in it. */
    static void settle(IntegratedServer server, Place3d.Home home) {
        Filling now = filling;
        if (now != null) {
            Compat.setTime(server, now.place.time);
        }
        ResourceKey<Level> dimension = ResourceKey.create(Registries.DIMENSION, Identifier.parse(home.dimension()));
        server.overworld().setRespawnData(LevelData.RespawnData.of(dimension, BlockPos.containing(home.x(), home.y() + 0.1, home.z()), home.yaw(), 0));
    }
}
