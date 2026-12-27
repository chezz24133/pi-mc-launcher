package dev.piclient.mixin;

import dev.piclient.Feature;
import net.minecraft.client.renderer.LightmapRenderStateExtractor;
import net.minecraft.client.renderer.state.LightmapRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(LightmapRenderStateExtractor.class)
abstract class LightmapMixin {
    @Inject(method = "extract", at = @At("TAIL"))
    private void piclient$bright(LightmapRenderState state, float delta, CallbackInfo ci) {
        if (Feature.FULLBRIGHT.on()) {
            state.ambientColor = LightmapRenderStateExtractor.WHITE;
            state.darknessEffectScale = 0f;
        }
    }
}
