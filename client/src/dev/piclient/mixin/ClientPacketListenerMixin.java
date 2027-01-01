package dev.piclient.mixin;

import dev.piclient.Bodies;
import dev.piclient.Postcard;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.ClientPacketListener;
import net.minecraft.network.protocol.game.ClientboundDamageEventPacket;
import net.minecraft.network.protocol.game.ClientboundPlayerCombatKillPacket;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** At the end of each: the network thread never gets that far. */
@Mixin(ClientPacketListener.class)
abstract class ClientPacketListenerMixin {
    @Inject(method = "handleDamageEvent", at = @At("TAIL"))
    private void piclient$hurt(ClientboundDamageEventPacket packet, CallbackInfo ci) {
        Bodies.hurt(Minecraft.getInstance(), packet.entityId(), packet.sourceType());
    }

    @Inject(method = "handlePlayerCombatKill", at = @At("TAIL"))
    private void piclient$died(ClientboundPlayerCombatKillPacket packet, CallbackInfo ci) {
        Minecraft mc = Minecraft.getInstance();
        if (mc.player != null && packet.playerId() == mc.player.getId()) {
            Postcard.died(mc, packet.message());
        }
    }
}
