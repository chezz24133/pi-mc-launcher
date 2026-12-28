package dev.piclient.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import com.mojang.blaze3d.pipeline.RenderTarget;
import com.mojang.blaze3d.resource.GraphicsResourceAllocator;
import dev.piclient.SmallWorld;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.LevelRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** render() has other parameters in 26.3 than in 26.4, so this only asks for the one it needs. */
@Mixin(LevelRenderer.class)
abstract class LevelRendererSmallWorldMixin {
    /** The real target while the world is drawn on the small one, otherwise null. */
    @Unique
    private RenderTarget piclient$full;

    @Inject(method = "render", at = @At("HEAD"))
    private void piclient$smaller(CallbackInfo info) {
        RenderTarget full = Minecraft.getInstance().gameRenderer.mainRenderTarget();
        RenderTarget small = SmallWorld.begin(full);
        if (small != null) {
            piclient$full = full;
            ((MainTargetAccessor) Minecraft.getInstance().gameRenderer).piclient$setMainRenderTarget(small);
        }
    }

    @Inject(method = "render", at = @At("RETURN"))
    private void piclient$stretch(CallbackInfo info, @Local(argsOnly = true) GraphicsResourceAllocator pool) {
        RenderTarget full = piclient$full;
        if (full != null) {
            piclient$full = null;
            ((MainTargetAccessor) Minecraft.getInstance().gameRenderer).piclient$setMainRenderTarget(full);
            SmallWorld.end(full, pool);
        }
    }
}
