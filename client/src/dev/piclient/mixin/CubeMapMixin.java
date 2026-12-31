package dev.piclient.mixin;

import dev.piclient.Scene;
import net.minecraft.client.renderer.CubeMap;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The picture around you behind the title screen. */
@Mixin(CubeMap.class)
abstract class CubeMapMixin {
    @Inject(method = "render", at = @At("HEAD"), cancellable = true)
    private void piclient$place(CallbackInfo ci) {
        if (Scene.draw()) {
            ci.cancel();
        }
    }
}
