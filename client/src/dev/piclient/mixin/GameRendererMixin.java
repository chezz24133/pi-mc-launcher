package dev.piclient.mixin;

import dev.piclient.Feature;
import net.minecraft.client.renderer.GameRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(GameRenderer.class)
abstract class GameRendererMixin {
    @Inject(method = "bobHurt", at = @At("HEAD"), cancellable = true)
    private void piclient$skip(CallbackInfo ci) {
        if (Feature.NO_HURT_TILT.on()) {
            ci.cancel();
        }
    }
}
