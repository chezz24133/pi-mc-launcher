package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;

/** What is named or placed differently between Minecraft versions. This one is for 1.21.11. */
public final class Compat {
    public static final boolean SAME_KEYS_AS_1_4 = false;
    /** The effect GameRendererBloomMixin runs, or null. */
    public static Identifier bloom;

    private Compat() {}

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

    public static void setBloom(Minecraft mc, Identifier effect) {
        bloom = effect;
    }
}
