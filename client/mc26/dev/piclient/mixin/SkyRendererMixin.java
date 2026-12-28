package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.ModifyExpressionValue;
import com.mojang.blaze3d.pipeline.RenderTarget;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.SkyRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/** In 26.3 the sky keeps the target it started with, which may be gone after a change of the 3D resolution. */
@Mixin(SkyRenderer.class)
abstract class SkyRendererMixin {
    @ModifyExpressionValue(
            method = "render",
            at = @At(value = "FIELD", target = "Lnet/minecraft/client/renderer/SkyRenderer;renderTarget:Lcom/mojang/blaze3d/pipeline/RenderTarget;"),
            require = 0) // 26.4 has no such field, and no such problem
    private RenderTarget piclient$current(RenderTarget first) {
        return Minecraft.getInstance().gameRenderer.mainRenderTarget();
    }
}
