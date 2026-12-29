package dev.piclient.mixin;

import dev.piclient.Film;
import net.minecraft.client.renderer.ViewArea;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The loaded part of the world stays around the player. Moving it to the camera and back would build it again each time. */
@Mixin(ViewArea.class)
abstract class ViewAreaFilmMixin {
    @Inject(method = "repositionCamera", at = @At("HEAD"), cancellable = true)
    private void piclient$stay(CallbackInfo ci) {
        if (Film.filming()) {
            ci.cancel();
        }
    }
}
