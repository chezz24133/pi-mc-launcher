package dev.piclient.mixin;

import dev.piclient.FreeLook;
import net.minecraft.network.protocol.game.ServerboundMovePlayerPacket;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Mutable;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** No server hears of an angle that the game doesn't know. It gets the one that looks the same way. */
@Mixin(ServerboundMovePlayerPacket.class)
abstract class MovePlayerPacketMixin {
    @Shadow @Final @Mutable protected float yRot;
    @Shadow @Final @Mutable protected float xRot;

    @Inject(method = "<init>*", at = @At("RETURN"))
    private void piclient$usual(CallbackInfo ci) {
        if (FreeLook.over(xRot)) {
            yRot = FreeLook.usualYaw(yRot, xRot);
            xRot = FreeLook.usualPitch(xRot);
        }
    }
}
