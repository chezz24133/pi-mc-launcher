package dev.piclient;

import com.mojang.blaze3d.platform.InputConstants;
import net.minecraft.client.Camera;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;
import net.minecraft.resources.Identifier;

/** What is named or placed differently between Minecraft versions. This one is for 26.3 and 26.4. */
public final class Compat {
    /** The effect GameRendererBloomMixin asks for, or null. */
    public static Identifier bloom;
    public static final boolean SAME_KEYS_AS_1_4 = true;

    private Compat() {}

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

    public static void setBloom(Minecraft mc, Identifier effect) {
        bloom = effect;
    }
}
