package dev.piclient;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import java.util.TreeSet;
import net.fabricmc.loader.api.FabricLoader;
import net.fabricmc.loader.api.ModContainer;
import net.fabricmc.loader.api.metadata.ModDependency;
import net.fabricmc.loader.api.metadata.ModEnvironment;
import net.fabricmc.loader.api.metadata.ModOrigin;
import net.minecraft.core.registries.BuiltInRegistries;
import org.slf4j.LoggerFactory;

/** Which mods someone needs to join your world, and which of theirs you lack. The launcher's world_mods.py gets them. */
final class GameMods {
    private static final Set<String> OURS = Set.of("minecraft", "java", "fabricloader", "mixinextras", "piclient");
    private static final int PIECE = 25; // mods in one message; the server takes 8 KB
    private static List<Mod> told;

    /** `adds`: it brings blocks, items or the like, and nobody without it can join. Never the file itself. */
    record Mod(String id, String name, String version, String sha1, boolean adds, List<String> needs) {}

    private GameMods() {}

    /** Reads every mod file, so not on the game's own thread. */
    static synchronized void tell() {
        if (told == null) {
            told = find();
            LoggerFactory.getLogger("Pi Client").info("Friends need {} of your mods: {}", told.stream().filter(Mod::adds).count(),
                    String.join(", ", told.stream().filter(Mod::adds).map(Mod::id).toList()));
        }
        for (int i = 0; i == 0 || i < told.size(); i += PIECE) {
            List<Mod> piece = told.subList(i, Math.min(told.size(), i + PIECE));
            Friends.send("mods", "mods", piece, "first", i == 0, "last", i + PIECE >= told.size());
        }
    }

    private static ModContainer outer(ModContainer mod) {
        ModContainer now = mod;
        while (now.getContainingMod().isPresent()) {
            now = now.getContainingMod().get();
        }
        return now;
    }

    private static List<Mod> find() {
        FabricLoader loader = FabricLoader.getInstance();
        Set<String> spaces = new TreeSet<>();
        BuiltInRegistries.REGISTRY.forEach(registry -> registry.keySet().forEach(key -> spaces.add(key.getNamespace())));
        spaces.remove("minecraft");
        Set<String> adds = new LinkedHashSet<>();
        for (String space : spaces) {
            loader.getModContainer(space).ifPresentOrElse(mod -> adds.add(outer(mod).getMetadata().getId()), () -> {
                // It calls its things differently from itself
                loader.getAllMods().stream().filter(m -> m.findPath("assets/" + space + "/lang").isPresent()).findFirst()
                        .ifPresent(mod -> adds.add(outer(mod).getMetadata().getId()));
            });
        }
        List<Mod> mods = new ArrayList<>();
        for (ModContainer mod : loader.getAllMods()) {
            String id = mod.getMetadata().getId();
            if (mod.getContainingMod().isPresent() || OURS.contains(id) || mod.getMetadata().getEnvironment() == ModEnvironment.CLIENT) {
                continue;
            }
            Set<String> needs = new TreeSet<>();
            for (ModDependency need : mod.getMetadata().getDependencies()) {
                if (need.getKind() == ModDependency.Kind.DEPENDS) {
                    loader.getModContainer(need.getModId()).map(m -> outer(m).getMetadata().getId())
                            .filter(n -> !n.equals(id) && !OURS.contains(n)).ifPresent(needs::add);
                }
            }
            mods.add(new Mod(id, mod.getMetadata().getName(), mod.getMetadata().getVersion().getFriendlyString(), fingerprint(mod),
                    adds.contains(id), List.copyOf(needs)));
        }
        return mods;
    }

    private static String fingerprint(ModContainer mod) {
        if (mod.getOrigin().getKind() != ModOrigin.Kind.PATH || mod.getOrigin().getPaths().size() != 1) {
            return "";
        }
        Path file = mod.getOrigin().getPaths().getFirst();
        if (!Files.isRegularFile(file)) {
            return "";
        }
        try (InputStream in = Files.newInputStream(file)) {
            MessageDigest digest = MessageDigest.getInstance("SHA-1"); // Modrinth can look it up
            byte[] piece = new byte[1 << 16];
            for (int n = in.read(piece); n > 0; n = in.read(piece)) {
                digest.update(piece, 0, n);
            }
            return HexFormat.of().formatHex(digest.digest());
        } catch (IOException | NoSuchAlgorithmException e) {
            return "";
        }
    }

    /** Names of the mods that keep you out of a world with these. */
    static List<String> missing(List<Mod> theirs) {
        List<String> names = new ArrayList<>();
        for (Mod mod : theirs) {
            if (!mod.adds()) {
                continue;
            }
            String mine = FabricLoader.getInstance().getModContainer(mod.id()).map(m -> m.getMetadata().getVersion().getFriendlyString()).orElse("");
            if (mine.isEmpty()) {
                names.add(mod.name());
            } else if (!mine.equals(mod.version())) {
                names.add(mod.name() + " " + mod.version() + " (you have " + mine + ")");
            }
        }
        return names;
    }
}
