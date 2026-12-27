package dev.piclient.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import dev.piclient.Feature;
import net.minecraft.client.renderer.WeatherEffectRenderer;
import net.minecraft.client.renderer.state.WeatherRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(WeatherEffectRenderer.class)
abstract class WeatherEffectRendererMixin {
    @Inject(method = "extractRenderState", at = @At("HEAD"), cancellable = true)
    private void piclient$skip(CallbackInfo ci, @Local(argsOnly = true) WeatherRenderState state) {
        if (Feature.NO_WEATHER.on()) {
            state.reset();
            ci.cancel();
        }
    }
}
