package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import com.mojang.blaze3d.vertex.PoseStack;
import dev.piclient.Emotes;
import dev.piclient.Lobby;
import net.minecraft.client.gui.render.pip.GuiEntityRenderer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import net.minecraft.client.renderer.entity.EntityRenderDispatcher;
import net.minecraft.client.renderer.entity.state.EntityRenderState;
import net.minecraft.client.renderer.state.level.CameraRenderState;
import org.joml.Quaternionf;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/** The game draws only one player in a menu at a time, as all of them share one picture. This puts a whole party into it. */
@Mixin(GuiEntityRenderer.class)
abstract class GuiEntityRendererMixin {
    @WrapOperation(method = "renderToTexture", at = @At(value = "INVOKE",
            target = "Lnet/minecraft/client/renderer/entity/EntityRenderDispatcher;submit(Lnet/minecraft/client/renderer/entity/state/EntityRenderState;Lnet/minecraft/client/renderer/state/level/CameraRenderState;DDDLcom/mojang/blaze3d/vertex/PoseStack;Lnet/minecraft/client/renderer/SubmitNodeCollector;)V"))
    private void piclient$everyone(EntityRenderDispatcher renderers, EntityRenderState state, CameraRenderState camera, double x, double y, double z,
            PoseStack stack, SubmitNodeCollector out, Operation<Void> original) {
        if (!(state instanceof Emotes.Holder holder) || holder.piclient$cast() == null) {
            original.call(renderers, state, camera, x, y, z, stack, out);
            return;
        }
        for (Lobby.Actor actor : holder.piclient$cast()) {
            stack.pushPose();
            try {
                stack.translate(-actor.x(), actor.y(), actor.z());
                stack.rotate(new Quaternionf().rotationZ(-actor.tilt()));
                stack.translate(0, -actor.middle(), 0);
                if (actor.under() != null) {
                    original.call(renderers, actor.under(), camera, x, y, z, stack, out);
                }
                original.call(renderers, actor.state(), camera, x, y, z, stack, out);
            } catch (RuntimeException e) { // another mod that doesn't expect a player without a world
                Lobby.failed(e);
            } finally {
                stack.popPose();
            }
        }
    }
}
