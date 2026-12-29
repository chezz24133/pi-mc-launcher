package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.wrapmethod.WrapMethod;
import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.renderpearl.api.device.GpuSurface;
import dev.piclient.Film;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/** Draws the extra frame of the camera in the world. Without a picture of the window, the game doesn't show it there. */
@Mixin(Minecraft.class)
abstract class MinecraftFilmMixin {
    @WrapMethod(method = "renderFrame")
    private void piclient$film(boolean advance, Operation<Void> draw) {
        Minecraft mc = (Minecraft) (Object) this;
        if (Film.begin(mc)) {
            try {
                draw.call(advance);
            } finally {
                Film.end(mc);
            }
        }
        draw.call(advance);
    }

    @WrapOperation(method = "renderFrame", at = @At(value = "INVOKE", target = "Lcom/mojang/renderpearl/api/device/GpuSurface;acquireNextTexture()V"))
    private void piclient$noWindow(GpuSurface window, Operation<Void> acquire) {
        if (!Film.filming()) {
            acquire.call(window);
        }
    }
}
