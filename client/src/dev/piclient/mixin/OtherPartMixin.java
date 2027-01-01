package dev.piclient.mixin;

import com.mojang.blaze3d.vertex.PoseStack;
import com.mojang.blaze3d.vertex.VertexConsumer;
import dev.piclient.BentPart;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Entity Model Features replaces the parts of everyone that a resource pack changes, like players with Fresh Moves. Its parts
 * don't draw themselves the way ModelPart does, so ModelPartMixin never hears of them. Does nothing without that mod.
 */
@Pseudo
@Mixin(targets = "traben.entity_model_features.models.parts.EMFModelPart", remap = false)
abstract class OtherPartMixin {
    /** The second name is the one that 1.21.11 has while it runs. Nothing else can look it up, as this mod isn't there to build with. */
    @Inject(method = {
        "render(Lcom/mojang/blaze3d/vertex/PoseStack;Lcom/mojang/blaze3d/vertex/VertexConsumer;III)V",
        "method_22699(Lnet/minecraft/class_4587;Lnet/minecraft/class_4588;III)V"
    }, at = @At("HEAD"), cancellable = true, remap = false)
    private void piclient$bent(PoseStack poses, VertexConsumer out, int light, int overlay, int color, CallbackInfo ci) {
        if (((BentPart) this).piclient$drawBent(poses, out, light, overlay, color)) {
            ci.cancel();
        }
    }
}
