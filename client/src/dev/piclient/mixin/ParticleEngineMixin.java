package dev.piclient.mixin;

import dev.piclient.Feature;
import net.minecraft.client.particle.ParticleEngine;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(ParticleEngine.class)
abstract class ParticleEngineMixin {
    @Inject(method = "add", at = @At("HEAD"), cancellable = true)
    private void piclient$skip(CallbackInfo ci) {
        if (Feature.NO_PARTICLES.on()) {
            ci.cancel();
        }
    }
}
