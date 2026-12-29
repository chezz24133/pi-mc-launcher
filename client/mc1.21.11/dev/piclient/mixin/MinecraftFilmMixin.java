package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.systems.RenderSystem;
import dev.piclient.Film;
import net.minecraft.client.DeltaTracker;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.GameRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/** Draws the frame of the camera in the world, then cleans up and draws the usual one over it. */
@Mixin(Minecraft.class)
abstract class MinecraftFilmMixin {
    @WrapOperation(method = "runTick", at = @At(value = "INVOKE",
            target = "Lnet/minecraft/client/renderer/GameRenderer;render(Lnet/minecraft/client/DeltaTracker;Z)V"))
    private void piclient$film(GameRenderer renderer, DeltaTracker time, boolean world, Operation<Void> draw) {
        Minecraft mc = (Minecraft) (Object) this;
        if (Film.begin(mc)) {
            try {
                draw.call(renderer, time, world);
            } finally {
                Film.end(mc);
            }
            RenderTarget target = mc.getMainRenderTarget();
            RenderSystem.getDevice().createCommandEncoder().clearColorAndDepthTextures(target.getColorTexture(), 0, target.getDepthTexture(), 1);
        }
        draw.call(renderer, time, world);
    }
}
