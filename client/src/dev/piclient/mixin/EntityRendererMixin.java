package dev.piclient.mixin;

import dev.piclient.Feature;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.entity.EntityRenderer;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(EntityRenderer.class)
abstract class EntityRendererMixin {
    @Inject(method = "extractShadow", at = @At("HEAD"), cancellable = true)
    private void piclient$noShadow(EntityRenderState state, Minecraft mc, Level level, CallbackInfo ci) {
        if (Feature.NO_SHADOWS.on()) {
            state.shadowPieces.clear();
            ci.cancel();
        }
    }
}
