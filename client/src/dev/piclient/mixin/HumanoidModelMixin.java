package dev.piclient.mixin;

import dev.piclient.Emotes;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.renderer.entity.state.HumanoidRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(HumanoidModel.class)
abstract class HumanoidModelMixin {
    @Inject(method = "setupAnim(Lnet/minecraft/client/renderer/entity/state/HumanoidRenderState;)V", at = @At("TAIL"))
    private void piclient$emote(HumanoidRenderState state, CallbackInfo ci) {
        if (state instanceof Emotes.Holder holder && holder.piclient$look() != null) {
            Emotes.apply(holder.piclient$look(), (HumanoidModel<?>) (Object) this, state);
        }
        if (state instanceof Emotes.Holder) {
            Emotes.bigHead((HumanoidModel<?>) (Object) this);
        }
    }
}
