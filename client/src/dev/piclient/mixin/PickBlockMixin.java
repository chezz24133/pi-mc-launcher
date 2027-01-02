package dev.piclient.mixin;

import dev.piclient.Pings;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The middle mouse button. It has another name in 1.21.11. */
@Mixin(Minecraft.class)
abstract class PickBlockMixin {
    @Inject(method = {"pickBlock", "pickBlockOrEntity"}, at = @At("HEAD"), cancellable = true)
    private void piclient$mark(CallbackInfo ci) {
        if (Pings.click((Minecraft) (Object) this)) {
            ci.cancel();
        }
    }
}
