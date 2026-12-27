package dev.piclient.mixin;

import dev.piclient.Feature;
import dev.piclient.PiClient;
import net.minecraft.client.renderer.culling.Frustum;
import net.minecraft.client.renderer.entity.EntityRenderDispatcher;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.boss.enderdragon.EnderDragon;
import net.minecraft.world.entity.boss.wither.WitherBoss;
import net.minecraft.world.entity.player.Player;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(EntityRenderDispatcher.class)
abstract class EntityRenderDispatcherMixin {
    @Inject(method = "shouldRender", at = @At("HEAD"), cancellable = true)
    private void piclient$hideFar(
            Entity entity, Frustum frustum, double x, double y, double z, float delta, CallbackInfoReturnable<Boolean> cir) {
        if (PiClient.tooFar(Feature.NEAR_ENTITIES, entity.distanceToSqr(x, y, z), 48)
                && !(entity instanceof Player || entity instanceof EnderDragon || entity instanceof WitherBoss)) {
            cir.setReturnValue(false);
        }
    }
}
