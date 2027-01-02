package dev.piclient;

import com.google.gson.Gson;
import com.google.gson.GsonBuilder;
import com.mojang.blaze3d.platform.InputConstants;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.ArrayList;
import java.util.EnumMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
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
    /** Saves the place you are at. 0: no key. */
    public static int placeKey;
    public static int emoteKey = InputConstants.KEY_B;
    public static int callKey = InputConstants.KEY_N;
    /** Goes limp, and gets up again. */
    public static int limpKey = InputConstants.KEY_X;
    /** Marks what you look at for your party. */
    public static int pingKey = InputConstants.KEY_Z;
    /** Shows your party a picture of what you see. */
    public static int shareKey = InputConstants.KEY_U;
    /** Saves the last half minute, see {@link Clips}. */
    public static int clipKey = InputConstants.KEY_I;
    /** Held to look around without turning. */
    public static int lookKey = InputConstants.KEY_LALT;
    /** JourneyMap opens its map with J. */
    public static int musicKey = FabricLoader.getInstance().isModLoaded("journeymap") ? InputConstants.KEY_COMMA : InputConstants.KEY_J;
    /** Favorite emotes, in the order of the number keys. */
    public static final List<String> EMOTES = new ArrayList<>(List.of(
            "wave", "pixel_bounce", "backflip", "disco_miner", "clap", "jelly_legs", "bow", "slime_hop", "victory"));
    /** The face you made in {@link FaceScreen}, or nothing: it is found in your skin. */
    public static String face = "";
    /** What is behind the title screen, see {@link Scene}. */
    public static String scene = "";
    /** For {@link Broadcast}: indexes into its lists, and whether it shows what you see instead of the camera. */
    public static int streamSize = 2;
    public static int streamRate = 2;
    public static boolean streamView;
    /** What whoever joins your world may do, see {@link Guests}. */
    static Guests.Role newGuests = Guests.Role.MEMBER;
    /** Faces you kept in {@link FaceScreen}. Empty: a free place. */
    static final String[] FACES = {"", "", "", "", "", ""};
    /** Switches a feature on or off without the menu. */
    public static final Map<Feature, Integer> KEYS = new EnumMap<>(Feature.class);
    public static int crosshairShape;
    public static int crosshairSize = Crosshair.SIZES[1];
    public static int crosshairColor;
    public static boolean menuSeen;
    public static Theme theme = Theme.EMBER;
    /** Indexes into the lists in {@link Bloom}. */
    public static int bloomStrength = 1;
    public static int bloomSpread = 1;
    public static int bloomStart = 1;
    public static final int[] HUD_SIZES = {75, 100, 125, 150, 200};
    public static int hudSize = 100;
    /** How sharp the 3D world is drawn, in percent of the window. */
    public static final int[] RESOLUTIONS = {100, 85, 75, 60, 50};
    public static int resolution = 100;
    public static Tuner.Mode mode = Tuner.Mode.MANUAL;
    /** Frames per second the tuner tries to reach. */
    public static int goal = 30;
    /** What the tuner changed, with the value from before. */
    public static final Map<String, Integer> TUNED = new LinkedHashMap<>();
    /** Where moved HUD parts are, as a share of the free screen space (0 to 1). */
    public static final Map<Feature, float[]> POSITIONS = new EnumMap<>(Feature.class);

    /** The HUD as it is in one world only, see {@link HudPresets}. */
    static final class Look {
        Map<String, Boolean> features = new LinkedHashMap<>();
        Map<String, float[]> positions = new LinkedHashMap<>();
        int hudSize = 100;
        String theme;
    }

    static final Map<String, Look> LOOKS = new LinkedHashMap<>();

    private static final class Data {
        Map<String, Boolean> features = new LinkedHashMap<>();
        Map<String, float[]> positions = new LinkedHashMap<>();
        /** By name: the numbers are different in Minecraft 1.21.11 and 26. */
        String menuKeyName;
        String zoomKeyName;
        String placeKeyName;
        String emoteKeyName;
        String callKeyName;
        String musicKeyName;
        String lookKeyName;
        String limpKeyName;
        String shareKeyName;
        String clipKeyName;
        String pingKeyName;
        List<String> emotes;
        String face;
        String scene;
        int streamSize = 2;
        int streamRate = 2;
        boolean streamView;
        boolean onlyVisitors;
        List<String> faces;
        Map<String, String> keys = new LinkedHashMap<>();
        int crosshairShape;
        int crosshairSize = Crosshair.SIZES[1];
        int crosshairColor;
        /** From Pi Client 1.4, which only ran on 26. */
        Integer menuKey;
        Integer zoomKey;
        boolean menuSeen;
        String theme;
        int bloomStrength = 1;
        int bloomSpread = 1;
        int bloomStart = 1;
        int hudSize = 100;
        int resolution = 100;
        String mode;
        int goal = 30;
        Map<String, Integer> tuned = new LinkedHashMap<>();
        Map<String, Look> looks = new LinkedHashMap<>();
    }

    private Settings() {}

    public static void load() {
        read();
        if (Boolean.getBoolean("piclient.friends.on")) { // switched on in the launcher
            Feature.FRIENDS.set(true);
        }
    }

    private static void read() {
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
                String key = data.keys == null ? null : data.keys.get(f.name());
                if (key != null) {
                    KEYS.put(f, InputConstants.getKey(key).getValue());
                }
            }
            menuSeen = data.menuSeen;
            for (Theme t : Theme.values()) {
                if (t.name().equals(data.theme)) {
                    theme = t;
                }
            }
            bloomStrength = Math.clamp(data.bloomStrength, 0, Bloom.STRENGTHS.length - 1);
            bloomSpread = Math.clamp(data.bloomSpread, 0, Bloom.SPREADS.length - 1);
            bloomStart = Math.clamp(data.bloomStart, 0, Bloom.STARTS.length - 1);
            hudSize = Math.clamp(data.hudSize, HUD_SIZES[0], HUD_SIZES[HUD_SIZES.length - 1]);
            crosshairShape = Math.clamp(data.crosshairShape, 0, Crosshair.SHAPES.length - 1);
            crosshairSize = Math.clamp(data.crosshairSize, Crosshair.SIZES[0], Crosshair.SIZES[Crosshair.SIZES.length - 1]);
            crosshairColor = Math.clamp(data.crosshairColor, 0, Crosshair.COLOR_NAMES.length - 1);
            resolution = Math.clamp(data.resolution, RESOLUTIONS[RESOLUTIONS.length - 1], RESOLUTIONS[0]);
            for (Tuner.Mode m : Tuner.Mode.values()) {
                if (m.name().equals(data.mode)) {
                    mode = m;
                }
            }
            goal = Math.clamp(data.goal, 10, 240);
            if (data.tuned != null) {
                TUNED.putAll(data.tuned);
            }
            if (data.looks != null) {
                data.looks.forEach((world, look) -> {
                    if (look != null && look.features != null && look.positions != null) {
                        LOOKS.put(world, look);
                    }
                });
            }
            menuKey = key(data.menuKeyName, data.menuKey, menuKey);
            zoomKey = key(data.zoomKeyName, data.zoomKey, zoomKey);
            placeKey = key(data.placeKeyName, null, 0);
            emoteKey = key(data.emoteKeyName, null, emoteKey);
            callKey = key(data.callKeyName, null, callKey);
            musicKey = key(data.musicKeyName, null, musicKey);
            lookKey = key(data.lookKeyName, null, lookKey);
            limpKey = key(data.limpKeyName, null, limpKey);
            shareKey = key(data.shareKeyName, null, shareKey);
            clipKey = key(data.clipKeyName, null, clipKey);
            pingKey = key(data.pingKeyName, null, pingKey);
            face = Face.read(data.face) == null ? "" : data.face;
            scene = data.scene == null ? "" : data.scene;
            streamSize = Math.clamp(data.streamSize, 0, Broadcast.SIZES.size() - 1);
            streamRate = Math.clamp(data.streamRate, 0, Broadcast.RATES.length - 1);
            streamView = data.streamView;
            newGuests = data.onlyVisitors ? Guests.Role.VISITOR : Guests.Role.MEMBER;
            for (int i = 0; data.faces != null && i < Math.min(FACES.length, data.faces.size()); i++) {
                FACES[i] = Face.read(data.faces.get(i)) == null ? "" : data.faces.get(i);
            }
            if (data.emotes != null) {
                EMOTES.clear();
                data.emotes.stream().filter(Objects::nonNull).distinct().forEach(EMOTES::add);
            }
        } catch (IOException | RuntimeException e) {
            LOG.warn("Could not read {}, using the defaults", FILE, e);
        }
    }

    private static int key(String name, Integer old, int byDefault) {
        if (name != null) {
            return InputConstants.getKey(name).getValue();
        }
        return old != null && Compat.SAME_KEYS_AS_1_4 ? old : byDefault;
    }

    private static String keyName(int key) {
        return Compat.key(key).getName();
    }

    public static void save() {
        Data data = new Data();
        for (Feature f : Feature.values()) {
            data.features.put(f.name(), f.on());
        }
        POSITIONS.forEach((f, at) -> data.positions.put(f.name(), at));
        data.menuKeyName = keyName(menuKey);
        data.zoomKeyName = keyName(zoomKey);
        data.placeKeyName = placeKey == 0 ? null : keyName(placeKey);
        data.emoteKeyName = keyName(emoteKey);
        data.callKeyName = keyName(callKey);
        data.musicKeyName = keyName(musicKey);
        data.lookKeyName = keyName(lookKey);
        data.limpKeyName = keyName(limpKey);
        data.shareKeyName = keyName(shareKey);
        data.clipKeyName = keyName(clipKey);
        data.pingKeyName = keyName(pingKey);
        data.emotes = EMOTES;
        data.face = face;
        data.scene = scene;
        data.streamSize = streamSize;
        data.streamRate = streamRate;
        data.streamView = streamView;
        data.onlyVisitors = newGuests == Guests.Role.VISITOR;
        data.faces = List.of(FACES);
        KEYS.forEach((f, key) -> data.keys.put(f.name(), keyName(key)));
        data.crosshairShape = crosshairShape;
        data.crosshairSize = crosshairSize;
        data.crosshairColor = crosshairColor;
        data.theme = theme.name();
        data.bloomStrength = bloomStrength;
        data.bloomSpread = bloomSpread;
        data.bloomStart = bloomStart;
        data.hudSize = hudSize;
        data.menuSeen = menuSeen;
        data.resolution = resolution;
        data.mode = mode.name();
        data.goal = goal;
        data.tuned.putAll(TUNED);
        HudPresets.saved();
        data.looks.putAll(LOOKS);
        Look usual = HudPresets.usual();
        if (usual != null) { // what you see now is only for this world
            data.features.putAll(usual.features);
            data.positions = usual.positions;
            data.hudSize = usual.hudSize;
            data.theme = usual.theme;
        }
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
