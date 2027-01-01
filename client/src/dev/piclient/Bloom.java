package dev.piclient;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Optional;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.packs.PackLocationInfo;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.PathPackResources;
import net.minecraft.server.packs.repository.PackSource;
import org.slf4j.LoggerFactory;

/**
 * A glow around everything bright. Minecraft can't change the numbers of a screen effect while it runs, so
 * packaging/build_client.py writes one effect for each combination of these settings.
 */
public final class Bloom {
    public static final String NAMESPACE = "piclient";
    public static final String[] STRENGTHS = {"Soft", "Medium", "Strong", "Dreamy"};
    public static final String[] SPREADS = {"Small", "Medium", "Wide"};
    public static final String[] STARTS = {"Lights", "Bright", "Most"};

    private Bloom() {}

    /** The chosen effect, or null when bloom is off. */
    static Identifier effect() {
        if (!Feature.BLOOM.on() || Cooldown.noBloom()) {
            return null;
        }
        return Identifier.fromNamespaceAndPath(
                NAMESPACE, "bloom_" + Settings.bloomStrength + "_" + Settings.bloomSpread + "_" + Settings.bloomStart);
    }

    /** Minecraft only finds a mod's shaders by itself when Fabric API is installed. */
    public static List<PackResources> withShaders(List<PackResources> packs) {
        Optional<Path> folder = FabricLoader.getInstance().getModContainer(NAMESPACE).flatMap(mod -> mod.findPath("shaderpack"));
        if (folder.isEmpty() || !Files.isDirectory(folder.get())) {
            LoggerFactory.getLogger("Pi Client").warn("The bloom shaders are missing");
            return packs;
        }
        List<PackResources> all = new ArrayList<>(packs);
        all.add(new PathPackResources(
                new PackLocationInfo("piclient_shaders", Component.literal("Pi Client"), PackSource.BUILT_IN, Optional.empty()),
                folder.get()));
        return all;
    }
}
