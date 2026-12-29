package dev.piclient;

import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.pipeline.TextureTarget;
import com.mojang.blaze3d.platform.InputConstants;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.authlib.exceptions.AuthenticationException;
import java.util.stream.Stream;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;
import net.minecraft.server.MinecraftServer;

/** What is named or placed differently between Minecraft versions. This one is for 26.3 and 26.4. */
public final class Compat {
    private static final boolean CAN_SCALE = Stream.of("iris", "vivecraft", "distanthorizons").noneMatch(FabricLoader.getInstance()::isModLoaded);
    /** The effect GameRendererBloomMixin asks for, or null. */
    public static Identifier bloom;
    public static final boolean SAME_KEYS_AS_1_4 = true;

    private Compat() {}

    public static String graphics() {
        return RenderSystem.getDevice().getDeviceInfo().name() + ", " + RenderSystem.getDevice().getDeviceInfo().backendName();
    }

    public static int refreshRate(Minecraft mc) {
        return Math.round(mc.getWindow().getActiveVideoMode().getRefreshRate());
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

    static boolean loading(Minecraft mc) {
        return mc.gui.overlay() != null;
    }
}
