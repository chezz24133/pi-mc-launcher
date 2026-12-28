package dev.piclient.mixin;

import com.mojang.blaze3d.pipeline.RenderTarget;
import net.minecraft.client.renderer.GameRenderer;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Mutable;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(GameRenderer.class)
interface MainTargetAccessor {
    @Mutable
    @Final
    @Accessor("mainRenderTarget")
    void piclient$setMainRenderTarget(RenderTarget target);
}
