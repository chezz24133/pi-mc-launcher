package dev.piclient.mixin;

import dev.piclient.Guests;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.network.ServerGamePacketListenerImpl;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Visitors of a hosted world hit nobody, and open no chests on wheels. 1.21.11 has one packet for both. */
@Mixin(ServerGamePacketListenerImpl.class)
abstract class GuestPacketsMixin {
    @Shadow
    public ServerPlayer player;

    @Inject(method = {"handleInteract", "handleAttack"}, at = @At("HEAD"), cancellable = true)
    private void piclient$handsOff(CallbackInfo ci) {
        if (Guests.onlyLooks(player.getUUID())) {
            ci.cancel();
        }
    }
}
