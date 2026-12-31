package dev.piclient.mixin;

import com.mojang.blaze3d.platform.Monitor;
import com.mojang.blaze3d.platform.ScreenManager;
import com.mojang.blaze3d.platform.VideoMode;
import com.mojang.blaze3d.platform.Window;
import dev.piclient.Fullscreen;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Fullscreen for Discord's overlay, see {@link Fullscreen}. This version of the game has no other fullscreen. */
@Mixin(Window.class)
abstract class WindowMixin {
    private static final String SWITCH = "Lorg/lwjgl/glfw/GLFW;glfwSetWindowMonitor(JJIIIII)V";

    @Shadow
    @Final
    private ScreenManager screenManager;

    @Shadow
    private boolean fullscreen;

    @Shadow
    private int width;

    @Shadow
    private int height;

    @Shadow
    private int framebufferWidth;

    @Shadow
    private int framebufferHeight;

    @Shadow
    private void refreshFramebufferSize() {
        throw new AssertionError();
    }

    private VideoMode piclient$own() {
        Monitor monitor = Fullscreen.ON && fullscreen ? screenManager.findBestMonitor((Window) (Object) this) : null;
        return monitor == null ? null : monitor.getCurrentMode();
    }

    @ModifyArg(method = "setMode", index = 4, at = @At(value = "INVOKE", target = SWITCH, ordinal = 0, remap = false))
    private int piclient$fullWidth(int chosen) {
        VideoMode own = piclient$own();
        return own == null ? chosen : own.getWidth();
    }

    @ModifyArg(method = "setMode", index = 5, at = @At(value = "INVOKE", target = SWITCH, ordinal = 0, remap = false))
    private int piclient$fullHeight(int chosen) {
        VideoMode own = piclient$own();
        return own == null ? chosen : own.getHeight();
    }

    @ModifyArg(method = "setMode", index = 6, at = @At(value = "INVOKE", target = SWITCH, ordinal = 0, remap = false))
    private int piclient$ownRate(int chosen) {
        VideoMode own = piclient$own();
        return own == null ? chosen : own.getRefreshRate();
    }

    @Inject(method = "setMode", at = @At("TAIL"))
    private void piclient$sizes(CallbackInfo ci) {
        VideoMode own = piclient$own();
        if (own != null) {
            Fullscreen.choose(width, height); // the game has just put the chosen mode there
            width = own.getWidth();
            height = own.getHeight();
        }
        if (Fullscreen.ON) {
            refreshFramebufferSize(); // no other event comes if the window was as large before
        }
    }

    @Inject(method = "refreshFramebufferSize", at = @At("TAIL"))
    private void piclient$drawSmaller(CallbackInfo ci) {
        Fullscreen.windowWidth = framebufferWidth;
        Fullscreen.windowHeight = framebufferHeight;
        if (piclient$stretched()) {
            framebufferWidth = Fullscreen.width;
            framebufferHeight = Fullscreen.height;
        }
    }

    private boolean piclient$stretched() {
        return Fullscreen.ON && fullscreen && Fullscreen.width > 0;
    }

    @ModifyVariable(method = "onFramebufferResize", at = @At("HEAD"), argsOnly = true, ordinal = 0)
    private int piclient$width(int real) {
        if (real == 0) {
            return 0; // minimized
        }
        Fullscreen.windowWidth = real;
        return piclient$stretched() ? Fullscreen.width : real;
    }

    @ModifyVariable(method = "onFramebufferResize", at = @At("HEAD"), argsOnly = true, ordinal = 1)
    private int piclient$height(int real) {
        if (real == 0) {
            return 0;
        }
        Fullscreen.windowHeight = real;
        return piclient$stretched() ? Fullscreen.height : real;
    }
}
