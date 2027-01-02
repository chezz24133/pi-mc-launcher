package dev.piclient;

import dev.piclient.mixin.WorldOpenFlowsInvoker;
import java.util.function.Function;
import net.minecraft.core.HolderLookup;
import net.minecraft.core.registries.Registries;
import net.minecraft.server.WorldLoader;
import net.minecraft.world.Difficulty;
import net.minecraft.world.level.GameType;
import net.minecraft.world.level.LevelSettings;
import net.minecraft.world.level.WorldDataConfiguration;
import net.minecraft.world.level.levelgen.WorldDimensions;
import net.minecraft.world.level.levelgen.WorldOptions;
import net.minecraft.world.level.storage.PrimaryLevelData;
import net.minecraft.world.clock.WorldClocks;
import net.minecraft.world.level.levelgen.WorldGenSettings;
import net.minecraft.world.level.storage.LevelDataAndDimensions;
import com.mojang.serialization.Dynamic;
import net.minecraft.server.WorldStem;
import net.minecraft.server.packs.repository.PackRepository;
import net.minecraft.world.level.storage.LevelStorageSource.LevelStorageAccess;
import java.util.Optional;
import net.minecraft.world.level.storage.LevelSummary;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.pipeline.TextureTarget;
import com.mojang.blaze3d.platform.InputConstants;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.authlib.exceptions.AuthenticationException;
import com.mojang.renderpearl.api.textures.GpuTextureView;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.util.stream.Stream;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.renderer.texture.TextureManager;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.network.chat.Component;
import net.minecraft.client.renderer.rendertype.RenderType;
import net.minecraft.client.renderer.rendertype.RenderTypes;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;
import net.minecraft.world.entity.EntityType;
import net.minecraft.world.entity.EntityTypes;
import org.lwjgl.sdl.SDLDialog;
import org.lwjgl.sdl.SDLError;
import org.lwjgl.sdl.SDL_DialogFileCallback;
import org.lwjgl.sdl.SDL_DialogFileFilter;
import org.lwjgl.system.MemoryUtil;
import java.nio.file.Path;
import java.util.function.BiConsumer;

/** What is named or placed differently between Minecraft versions. This one is for 26.3 and 26.4. */
public final class Compat {
    private static final boolean CAN_SCALE = Stream.of("iris", "vivecraft", "distanthorizons").noneMatch(FabricLoader.getInstance()::isModLoaded);
    /** The effect GameRendererBloomMixin asks for, or null. */
    public static Identifier bloom;
    public static final boolean SAME_KEYS_AS_1_4 = true;

    private static SDL_DialogFileCallback fileChosen; // both have to live as long as the window is open
    private static SDL_DialogFileFilter.Buffer fileKinds;

    private Compat() {}

    /** In the browser. */
    static void openPage(String address) {
        com.mojang.blaze3d.Blaze3D.openUri(java.net.URI.create(address));
    }

    /** Or a file, in the program for it. */
    static void openFolder(Path folder) {
        com.mojang.blaze3d.Blaze3D.openPath(folder);
    }

    /** The system's own window for that. ending: null for every file. done: on any thread, with the file, or with what went wrong. */
    static void chooseFile(Minecraft mc, String title, String ending, BiConsumer<Path, String> done) {
        if (fileChosen != null) {
            fileChosen.free(); // the last window is long closed, as only one is opened at a time
            fileChosen = null;
        }
        if (fileKinds == null) {
            fileKinds = SDL_DialogFileFilter.calloc(1);
            fileKinds.get(0).name(MemoryUtil.memUTF8("Pi Client emote")).pattern(MemoryUtil.memUTF8("piemote"));
        }
        fileChosen = SDL_DialogFileCallback.create((user, files, filter) -> {
            long first = files == 0 ? 0 : MemoryUtil.memGetAddress(files);
            String problem = files == 0 ? String.valueOf(SDLError.SDL_GetError()) : "";
            done.accept(first == 0 ? null : Path.of(MemoryUtil.memUTF8(first)), problem);
        });
        SDLDialog.SDL_ShowOpenFileDialog(fileChosen, 0, mc.getWindow().handle(), ending == null ? null : fileKinds, (CharSequence) null, false);
    }

    public static String graphics() {
        return RenderSystem.getDevice().getDeviceInfo().name() + ", " + RenderSystem.getDevice().getDeviceInfo().backendName();
    }

    public static int refreshRate(Minecraft mc) {
        return Math.round(mc.getWindow().getActiveVideoMode().getRefreshRate());
    }

    static RenderTarget mainTarget(Minecraft mc) {
        return mc.gameRenderer.mainRenderTarget();
    }

    static RenderTarget newTarget(RenderTarget full, int w, int h) {
        return new TextureTarget("Pi Client 3D", w, h, full.getColorTexture().getFormat(), full.getDepthTexture().getFormat());
    }

    /** Shader and VR mods bring their own way to draw the world. */
    public static boolean canScale() {
        return CAN_SCALE;
    }

    public static InputConstants.Key key(int key) {
        return InputConstants.Type.KEYBOARD.getOrCreate(key);
    }

    public static Screen screen(Minecraft mc) {
        return mc.gui.screen();
    }

    public static void setScreen(Minecraft mc, Screen screen) {
        mc.gui.setScreen(screen);
    }

    public static boolean hudHidden(Minecraft mc) {
        return mc.gui.hud.isHidden();
    }

    public static boolean isKeyDown(Minecraft mc, int key) {
        return InputConstants.isKeyDown(key);
    }

    public static Camera camera(Minecraft mc) {
        return mc.gameRenderer.mainCamera();
    }

    public static long dayTime(Minecraft mc) {
        return mc.level.getOverworldClockTime();
    }

    public static void showMessage(Minecraft mc, Component text) {
        mc.player.sendSystemMessage(text);
    }

    /** Minecraft only passes on typed letters while something asked for them. */
    public static void setTyping(Minecraft mc, Object owner, boolean on) {
        if (on) {
            mc.textInputManager().startTextInput(owner);
        } else {
            mc.textInputManager().stopTextInput(owner);
        }
    }

    public static void setBloom(Minecraft mc, Identifier effect) {
        bloom = effect;
    }

    /** Tells Mojang that this player signs in to the friends server, the same as joining a Minecraft server. */
    static void proveLogin(Minecraft mc, String proof) throws AuthenticationException {
        mc.services().sessionService().joinServer(mc.getUser().getProfileId(), mc.getUser().getAccessToken(), proof);
    }

    /** The same as "Open to LAN", without commands for the guests. */
    static boolean publish(IntegratedServer server, int port) {
        return server.publishServer(MinecraftServer.MultiplayerScope.LAN, false, port);
    }

    static void unpublish(IntegratedServer server) {
        server.unpublishServer();
    }

    /** 26.4 has other classes for textures than 26.3, so this looks for the methods by name. */
    static void upload(int slot, ByteBuffer bytes, int w, int h) {
        try {
            Object texture = TextureManager.class.getMethod("getTexture", Identifier.class)
                    .invoke(Minecraft.getInstance().getTextureManager(), pictureTexture(slot));
            Method view = Stream.of(texture.getClass().getMethods()).filter(m -> m.getParameterCount() == 0 && m.getReturnType() == GpuTextureView.class)
                    .findFirst().orElseThrow(NoSuchMethodException::new);
            view.setAccessible(true);
            RenderSystem.getDevice().createCommandEncoder().writeToTexture(((GpuTextureView) view.invoke(texture)).texture(), bytes, 0, 0, 0, 0, w, h);
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException("Textures work differently in this version", e);
        }
    }

    static void upload(int slot, int[] colors, int w, int h) {
        ByteBuffer bytes = bytes(colors);
        try {
            upload(slot, bytes, w, h);
        } finally {
            MemoryUtil.memFree(bytes);
        }
    }

    /** A picture of a call: slot is from 0 to 7, 8 for the video, or -1 for plain white. */
    static Identifier pictureTexture(int slot) {
        return Identifier.fromNamespaceAndPath(Bloom.NAMESPACE, "textures/call/" + (slot < 0 ? "plain" : slot) + ".png");
    }

    private static ByteBuffer bytes(int[] colors) {
        ByteBuffer bytes = MemoryUtil.memAlloc(colors.length * 4);
        for (int i = 0; i < colors.length; i++) {
            bytes.putInt(i * 4, Integer.reverseBytes(colors[i] << 8 | 255)); // red comes first in memory
        }
        return bytes;
    }

    static EntityType<?> playerType() {
        return EntityTypes.PLAYER;
    }

    static boolean loading(Minecraft mc) {
        return mc.gui.overlay() != null;
    }

    /** For a skin of which every pixel is there or not. */
    public static RenderType solid(Identifier texture) {
        return RenderTypes.entityCutout(texture);
    }

    /** Null: opening it would ask something first. On a thread of its own. mini: it is one of ours, which nobody has to be warned about. */
    static WorldStem readWorld(Minecraft mc, LevelStorageAccess access, PackRepository packs, boolean mini) throws Exception {
        Dynamic<?> data = access.getUnfixedDataTag(false);
        LevelSummary about = access.fixAndGetSummaryFromTag(data);
        if (about.requiresFileFixing() || !Backstage.plain(about)) {
            return null;
        }
        WorldStem stem = mc.createWorldOpenFlows().loadWorldStem(access, data, false, packs);
        return mini ? stem : Backstage.plain(stem, s -> s.worldDataAndGenSettings().data());
    }

    static void openWorld(Minecraft mc, LevelStorageAccess access, PackRepository packs, WorldStem stem, boolean fresh) {
        mc.doWorldLoad(access, packs, stem, Optional.empty(), fresh);
    }

    /** A new world in creative mode, with cheats. */
    static WorldStem newWorld(Minecraft mc, PackRepository packs, String name, Function<HolderLookup.Provider, WorldDimensions> dimensions) throws Exception {
        LevelSettings settings = new LevelSettings(name, GameType.CREATIVE, new LevelSettings.DifficultySettings(Difficulty.NORMAL, false, false), true, WorldDataConfiguration.DEFAULT);
        WorldOptions options = new WorldOptions(0, false, false);
        return ((WorldOpenFlowsInvoker) mc.createWorldOpenFlows()).piclient$load(new WorldLoader.PackConfig(packs, WorldDataConfiguration.DEFAULT, false, false), all -> {
            WorldDimensions made = dimensions.apply(all.datapackWorldRegistries());
            WorldDimensions.Complete done = made.bake(all.datapackDimensions().lookupOrThrow(Registries.LEVEL_STEM));
            return new WorldLoader.DataLoadOutput<>(new LevelDataAndDimensions.WorldDataAndGenSettings(
                    new PrimaryLevelData(settings, done.specialWorldProperty(), done.lifecycle()), new WorldGenSettings(options, made)), done.dimensionsRegistryAccess());
        }, WorldStem::new);
    }

    static void setTime(IntegratedServer server, int time) {
        server.clockManager().setTotalTicks(server.registryAccess().lookupOrThrow(Registries.WORLD_CLOCK).getOrThrow(WorldClocks.OVERWORLD), time);
    }
}
