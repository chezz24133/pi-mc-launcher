package dev.piclient.mixin;

import dev.piclient.Cooldown;
import net.minecraft.client.Options;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(Options.class)
abstract class RenderDistanceMixin {
    @Inject(method = "getEffectiveRenderDistance", at = @At("RETURN"), cancellable = true)
    private void piclient$cooler(CallbackInfoReturnable<Integer> cir) {
        int less = Cooldown.distance(cir.getReturnValueI());
        if (less != cir.getReturnValueI()) {
            cir.setReturnValue(less);
        }
    }
}
