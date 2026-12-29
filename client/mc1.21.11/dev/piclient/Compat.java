package dev.piclient;

import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.pipeline.TextureTarget;
import com.mojang.blaze3d.platform.InputConstants;
import com.mojang.blaze3d.systems.RenderSystem;
import java.util.stream.Stream;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;

/** What is named or placed differently between Minecraft versions. This one is for 1.21.11. */
public final class Compat {
    public static final boolean SAME_KEYS_AS_1_4 = false;
    private static final boolean CAN_SCALE = Stream.of("iris", "vivecraft", "distanthorizons").noneMatch(FabricLoader.getInstance()::isModLoaded);
    /** The effect GameRendererBloomMixin runs, or null. */
    public static Identifier bloom;

    private Compat() {}

    public static String graphics() {
        return RenderSystem.getDevice().getRenderer();
    }

    public static int refreshRate(Minecraft mc) {
        return mc.getWindow().getRefreshRate();
    }

    static RenderTarget newTarget(RenderTarget full, int w, int h) {
        return new TextureTarget("Pi Client 3D", w, h, true);
    }

    /** Shader and VR mods bring their own way to draw the world. */
    public static boolean canScale() {
        return CAN_SCALE;
    }

    public static InputConstants.Key key(int key) {
        return InputConstants.Type.KEYSYM.getOrCreate(key);
    }

    public static Screen screen(Minecraft mc) {
        return mc.screen;
    }

    public static void setScreen(Minecraft mc, Screen screen) {
        mc.setScreen(screen);
    }

    public static boolean hudHidden(Minecraft mc) {
        return mc.options.hideGui;
    }

    public static boolean isKeyDown(Minecraft mc, int key) {
        return InputConstants.isKeyDown(mc.getWindow(), key);
    }

    public static Camera camera(Minecraft mc) {
        return mc.gameRenderer.getMainCamera();
    }

    public static long dayTime(Minecraft mc) {
        return mc.level.getDayTime();
    }

    public static void showMessage(Minecraft mc, Component text) {
        mc.player.displayClientMessage(text, false);
    }

    /** Typed letters always arrive in this version. */
    public static void setTyping(Minecraft mc, Object owner, boolean on) {}

    public static void setBloom(Minecraft mc, Identifier effect) {
        bloom = effect;
    }
}
