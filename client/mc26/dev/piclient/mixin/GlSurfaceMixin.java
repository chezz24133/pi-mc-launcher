package dev.piclient.mixin;

import com.mojang.renderpearl.api.device.GpuSurface;
import com.mojang.renderpearl.api.device.SurfaceException;
import com.mojang.renderpearl.api.textures.GpuTextureView;
import com.mojang.renderpearl.backend.api.CommandEncoderBackend;
import com.mojang.renderpearl.backend.opengl.GlSurface;
import dev.piclient.LoadingThread;
import org.slf4j.LoggerFactory;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The game's side of the visible window. It waits as long as {@link LoadingThread} draws there. */
@Mixin(value = GlSurface.class, remap = false)
abstract class GlSurfaceMixin {
    @Shadow
    public abstract void configure(GpuSurface.Configuration to) throws SurfaceException;

    @Inject(method = "configure", at = @At("HEAD"), cancellable = true)
    private void piclient$later(GpuSurface.Configuration to, CallbackInfo ci) {
        if (LoadingThread.busy()) {
            LoadingThread.size(to.width(), to.height());
            LoadingThread.later(() -> {
                try {
                    configure(to);
                } catch (SurfaceException e) {
                    LoggerFactory.getLogger("Pi Client").warn("The window isn't ready after loading", e);
                }
            });
            ci.cancel();
        }
    }

    @Inject(method = "blitFromTexture", at = @At("HEAD"), cancellable = true)
    private void piclient$notYet(CommandEncoderBackend encoder, GpuTextureView picture, CallbackInfo ci) {
        LoadingThread.finishWithoutOverlay();
        if (LoadingThread.busy()) {
            ci.cancel();
        }
    }

    @Inject(method = "present", at = @At("HEAD"), cancellable = true)
    private void piclient$notYet(CallbackInfo ci) {
        if (LoadingThread.busy()) {
            ci.cancel();
        }
    }
}
