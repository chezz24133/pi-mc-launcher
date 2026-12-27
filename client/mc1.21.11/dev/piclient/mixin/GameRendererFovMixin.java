package dev.piclient.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import dev.piclient.PiClient;
import net.minecraft.client.renderer.GameRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(GameRenderer.class)
abstract class GameRendererFovMixin {
    @Inject(method = "getFov", at = @At("RETURN"), cancellable = true)
    private void piclient$zoom(CallbackInfoReturnable<Float> cir, @Local(argsOnly = true) boolean world) {
        if (world) { // the hand uses its own, fixed field of view
            cir.setReturnValue(PiClient.zoomed(cir.getReturnValue()));
        }
    }
}
