package dev.piclient.mixin;

import com.mojang.blaze3d.platform.Window;
import dev.piclient.LoadingThread;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Window.class)
abstract class WindowMixin {
    @Shadow
    @Final
    private long handle;

    @Shadow
    public abstract int getWidth();

    @Shadow
    public abstract int getHeight();

    /** Minecraft 26.3 has two of them, and without the star only the first would count. */
    @Inject(method = "<init>*", at = @At("TAIL"))
    private void piclient$loading(CallbackInfo ci) {
        LoadingThread.begin(handle, getWidth(), getHeight());
    }

    @Inject(method = "onFramebufferResize", at = @At("TAIL"))
    private void piclient$size(CallbackInfo ci) {
        LoadingThread.size(getWidth(), getHeight());
    }
}
