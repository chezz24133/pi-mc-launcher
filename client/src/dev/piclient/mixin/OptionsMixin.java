package dev.piclient.mixin;

import dev.piclient.Feature;
import net.minecraft.client.CloudStatus;
import net.minecraft.client.Options;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(Options.class)
abstract class OptionsMixin {
    // Only what the renderer reads. The saved video setting stays as it is
    @Inject(method = "getCloudStatus", at = @At("HEAD"), cancellable = true)
    private void piclient$noClouds(CallbackInfoReturnable<CloudStatus> cir) {
        if (Feature.NO_CLOUDS.on()) {
            cir.setReturnValue(CloudStatus.OFF);
        }
    }
}
