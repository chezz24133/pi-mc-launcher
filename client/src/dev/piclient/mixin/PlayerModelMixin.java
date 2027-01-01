package dev.piclient.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import dev.piclient.Emotes;
import net.minecraft.client.model.HumanoidModel;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.world.entity.HumanoidArm;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Other mods pose the player here too. The high priority puts this behind all of them, or they would move single arms. */
@Mixin(value = PlayerModel.class, priority = 5000)
abstract class PlayerModelMixin {
    @Inject(method = "setupAnim(Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;)V", at = @At("HEAD"))
    private void piclient$usualBody(AvatarRenderState state, CallbackInfo ci) {
        Emotes.Twin twin = ((Emotes.Holder) state).piclient$twin();
        if (twin != null) {
            twin.usualBody((HumanoidModel<?>) (Object) this);
        }
    }

    @Inject(method = "setupAnim(Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;)V", at = @At("TAIL"))
    private void piclient$emoteLast(AvatarRenderState state, CallbackInfo ci) {
        Emotes.Look look = ((Emotes.Holder) state).piclient$look();
        if (look != null) {
            Emotes.applyLast(look, (HumanoidModel<?>) (Object) this, state);
        }
        Emotes.bigHead((HumanoidModel<?>) (Object) this);
        Emotes.Twin twin = ((Emotes.Holder) state).piclient$twin();
        if (twin != null) {
            twin.same((HumanoidModel<?>) (Object) this);
        }
    }

    @Inject(method = "translateToHand(Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;Lnet/minecraft/world/entity/HumanoidArm;Lcom/mojang/blaze3d/vertex/PoseStack;)V", at = @At("TAIL"))
    private void piclient$forearm(AvatarRenderState state, HumanoidArm hand, PoseStack poses, CallbackInfo ci) {
        Emotes.toForearm(((HumanoidModel<?>) (Object) this).getArm(hand), poses);
    }
}
