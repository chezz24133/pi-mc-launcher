package dev.piclient.mixin;

import dev.piclient.Bodies;
import net.minecraft.client.multiplayer.ClientLevel;
import net.minecraft.world.entity.Entity;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(ClientLevel.class)
abstract class ClientLevelMixin {
    @Inject(method = "removeEntity", at = @At("HEAD"))
    private void piclient$bodyStays(int id, Entity.RemovalReason why, CallbackInfo ci) {
        Bodies.leaves((ClientLevel) (Object) this, id);
    }
}
