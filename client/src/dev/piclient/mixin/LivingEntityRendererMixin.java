package dev.piclient.mixin;

import dev.piclient.Compat;
import dev.piclient.Emotes;
import net.minecraft.client.renderer.entity.LivingEntityRenderer;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import net.minecraft.client.renderer.entity.state.LivingEntityRenderState;
import net.minecraft.client.renderer.rendertype.RenderType;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(LivingEntityRenderer.class)
abstract class LivingEntityRendererMixin {
    @Inject(method = "getRenderType", at = @At("HEAD"), cancellable = true)
    private void piclient$solid(LivingEntityRenderState state, boolean visible, boolean ghost, boolean glows, CallbackInfoReturnable<RenderType> cir) {
        if (state instanceof AvatarRenderState player && ((Emotes.Holder) player).piclient$solid()) {
            cir.setReturnValue(Compat.solid(player.skin.body().texturePath()));
        }
    }
}
