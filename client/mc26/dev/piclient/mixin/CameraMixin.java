package dev.piclient.mixin;

import dev.piclient.PiClient;
import net.minecraft.client.Camera;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(Camera.class)
abstract class CameraMixin {
    @Inject(method = "calculateFov", at = @At("RETURN"), cancellable = true)
    private void piclient$zoom(CallbackInfoReturnable<Float> cir) {
        cir.setReturnValue(PiClient.zoomed(cir.getReturnValue()));
    }
}
