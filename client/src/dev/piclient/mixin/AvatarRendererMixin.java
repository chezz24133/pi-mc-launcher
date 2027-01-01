package dev.piclient.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import dev.piclient.Bodies;
import dev.piclient.Emotes;
import dev.piclient.FaceLayer;
import dev.piclient.Faces;
import dev.piclient.Feature;
import net.minecraft.client.model.player.PlayerModel;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.client.renderer.entity.player.AvatarRenderer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.world.entity.Avatar;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(AvatarRenderer.class)
abstract class AvatarRendererMixin extends LivingEntityRenderer<Avatar, AvatarRenderState, PlayerModel> {
    private AvatarRendererMixin() {
        super(null, null, 0);
    }

    @Inject(method = "<init>", at = @At("TAIL"))
    private void piclient$face(CallbackInfo ci) {
        addLayer(new FaceLayer(this));
    }

    @Inject(method = "extractRenderState(Lnet/minecraft/world/entity/Avatar;Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;F)V",
            at = @At("TAIL"))
    private void piclient$emote(Avatar player, AvatarRenderState state, float part, CallbackInfo ci) {
        Emotes.Holder holder = (Emotes.Holder) state;
        Emotes.Look limp = Bodies.look(player, state, part);
        holder.piclient$look(limp != null ? limp : Emotes.look(player.getUUID(), part));
        holder.piclient$flat(limp == null && Feature.PAPER.on());
        holder.piclient$face(Faces.look(player.getUUID(), state.skin));
    }

    @Inject(method = "scale(Lnet/minecraft/client/renderer/entity/state/AvatarRenderState;Lcom/mojang/blaze3d/vertex/PoseStack;)V", at = @At("TAIL"))
    private void piclient$paper(AvatarRenderState state, PoseStack poses, CallbackInfo ci) {
        if (((Emotes.Holder) state).piclient$flat()) {
            poses.scale(1, 1, 0.08f);
        }
    }
}
