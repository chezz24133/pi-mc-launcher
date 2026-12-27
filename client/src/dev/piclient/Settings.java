package dev.piclient;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.mojang.blaze3d.platform.InputConstants;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.EnumMap;
import java.util.LinkedHashMap;
import java.util.Map;
import net.fabricmc.loader.api.FabricLoader;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** Saved per profile in config/pi-client.json. */
public final class Settings {
    private static final Logger LOG = LoggerFactory.getLogger("Pi Client");
    private static final Gson GSON = new GsonBuilder().setPrettyPrinting().create();
    private static final Path FILE = FabricLoader.getInstance().getConfigDir().resolve("pi-client.json");

    /** Meteor opens its own menu with Right Shift. */
    private static final int DEFAULT_MENU_KEY =
            FabricLoader.getInstance().isModLoaded("meteor-client") ? InputConstants.KEY_RCONTROL : InputConstants.KEY_RSHIFT;

    public static int menuKey = DEFAULT_MENU_KEY;
    public static int zoomKey = InputConstants.KEY_C;
    public static boolean menuSeen;
    /** Where moved HUD parts are, as a share of the free screen space (0 to 1). */
    public static final Map<Feature, float[]> POSITIONS = new EnumMap<>(Feature.class);

    private static final class Data {
        Map<String, Boolean> features = new LinkedHashMap<>();
        Map<String, float[]> positions = new LinkedHashMap<>();
        int menuKey = DEFAULT_MENU_KEY;
        int zoomKey = InputConstants.KEY_C;
        boolean menuSeen;
    }

    private Settings() {}

    public static void load() {
        if (!Files.exists(FILE)) {
            return;
        }
        try {
            Data data = GSON.fromJson(Files.readString(FILE), Data.class);
            if (data == null) {
                return;
            }
            for (Feature f : Feature.values()) {
                Boolean on = data.features == null ? null : data.features.get(f.name());
                f.set(on == null ? f.byDefault : on);
                float[] at = data.positions == null ? null : data.positions.get(f.name());
                if (at != null && at.length == 2 && Float.isFinite(at[0]) && Float.isFinite(at[1])) {
                    POSITIONS.put(f, at);
                }
            }
            menuKey = data.menuKey;
            zoomKey = data.zoomKey;
            menuSeen = data.menuSeen;
        } catch (IOException | RuntimeException e) {
            LOG.warn("Could not read {}, using the defaults", FILE, e);
        }
    }

    public static void save() {
        Data data = new Data();
        for (Feature f : Feature.values()) {
            data.features.put(f.name(), f.on());
        }
        POSITIONS.forEach((f, at) -> data.positions.put(f.name(), at));
        data.menuKey = menuKey;
        data.zoomKey = zoomKey;
        data.menuSeen = menuSeen;
        try {
            Files.createDirectories(FILE.getParent());
            Path temp = FILE.resolveSibling(FILE.getFileName() + ".tmp");
            Files.writeString(temp, GSON.toJson(data));
            Files.move(temp, FILE, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException e) {
            LOG.warn("Could not save {}", FILE, e);
        }
    }
}
