package dev.piclient.mixin;

import dev.piclient.Feature;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.client.renderer.WeatherEffectRenderer;
import net.minecraft.client.renderer.state.level.WeatherRenderState;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(WeatherEffectRenderer.class)
abstract class WeatherEffectRendererMixin {
    @Inject(method = "extractRenderState", at = @At("HEAD"), cancellable = true)
    private void piclient$skip(ClientLevel level, float delta, Vec3 camera, WeatherRenderState state, CallbackInfo ci) {
        if (Feature.NO_WEATHER.on()) {
            state.reset();
            ci.cancel();
        }
    }
}
