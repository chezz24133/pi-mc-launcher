package dev.piclient.mixin;

import com.mojang.blaze3d.platform.Monitor;
import com.mojang.blaze3d.platform.MonitorManager;
import com.mojang.blaze3d.platform.VideoMode;
import com.mojang.blaze3d.platform.Window;
import dev.piclient.Fullscreen;
import dev.piclient.LoadingThread;
import java.util.Optional;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(Window.class)
abstract class WindowMixin {
    @Shadow
    @Final
    private long handle;

    @Shadow
    @Final
    private MonitorManager monitorManager;

    @Shadow
    private Optional<VideoMode> preferredFullscreenVideoMode;

    @Shadow
    private boolean exclusiveFullscreen;

    @Shadow
    private int framebufferWidth;

    @Shadow
    private int framebufferHeight;

    @Shadow
    public abstract Window.FramebufferSize queryFramebufferSize();

    @Shadow
    private boolean isWindowFullscreen() {
        throw new AssertionError();
    }

    @Shadow
    private boolean applyBorderlessFullscreen() {
        throw new AssertionError();
    }

    /** Minecraft 26.3 has two of them, and without the star only the first would count. */
    @Inject(method = "<init>*", at = @At("TAIL"))
    private void piclient$loading(CallbackInfo ci) {
        Window.FramebufferSize real = queryFramebufferSize();
        LoadingThread.begin(handle, real.width(), real.height());
    }

    @Inject(method = "onFramebufferResize", at = @At("TAIL"))
    private void piclient$size(CallbackInfo ci) {
        Window.FramebufferSize real = queryFramebufferSize();
        LoadingThread.size(real.width(), real.height());
    }

    // Fullscreen for Discord's overlay

    private boolean piclient$stretched() {
        return Fullscreen.ON && Fullscreen.width > 0 && exclusiveFullscreen && isWindowFullscreen();
    }

    @Inject(method = "applyExclusiveFullscreen", at = @At("HEAD"), cancellable = true)
    private void piclient$keepTheMode(CallbackInfoReturnable<Boolean> cir) {
        Monitor monitor = Fullscreen.ON ? monitorManager.findBestMonitor((Window) (Object) this) : null;
        if (monitor != null) {
            VideoMode mode = monitor.getPreferredVideoMode(preferredFullscreenVideoMode);
            Fullscreen.choose(mode.getWidth(), mode.getHeight());
            cir.setReturnValue(applyBorderlessFullscreen());
        }
    }

    /** The game remembers the answer as the player's setting. */
    @Inject(method = "isExclusiveFullscreen", at = @At("HEAD"), cancellable = true)
    private void piclient$isExclusive(CallbackInfoReturnable<Boolean> cir) {
        if (piclient$stretched()) {
            cir.setReturnValue(true);
        }
    }

    @Inject(method = "refreshFramebufferSize", at = @At("TAIL"))
    private void piclient$drawSmaller(CallbackInfo ci) {
        if (piclient$stretched()) {
            framebufferWidth = Fullscreen.width;
            framebufferHeight = Fullscreen.height;
        }
    }

    @ModifyVariable(method = "onFramebufferResize", at = @At("HEAD"), argsOnly = true, ordinal = 0)
    private int piclient$width(int real) {
        return real > 0 && piclient$stretched() ? Fullscreen.width : real;
    }

    @ModifyVariable(method = "onFramebufferResize", at = @At("HEAD"), argsOnly = true, ordinal = 1)
    private int piclient$height(int real) {
        return real > 0 && piclient$stretched() ? Fullscreen.height : real;
    }
}
