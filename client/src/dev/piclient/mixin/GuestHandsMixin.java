package dev.piclient.mixin;

import dev.piclient.Guests;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.network.protocol.game.ClientboundBlockUpdatePacket;
import net.minecraft.network.protocol.game.ServerboundPlayerActionPacket;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.level.ServerPlayer;
import net.minecraft.server.level.ServerPlayerGameMode;
import net.minecraft.world.InteractionResult;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Visitors of a hosted world change no blocks and use no items. */
@Mixin(ServerPlayerGameMode.class)
abstract class GuestHandsMixin {
    @Shadow
    @Final
    protected ServerPlayer player;
    @Shadow
    protected ServerLevel level;

    @Inject(method = "handleBlockBreakAction", at = @At("HEAD"), cancellable = true)
    private void piclient$keepBlock(BlockPos pos, ServerboundPlayerActionPacket.Action action, Direction side, int top, int sequence, CallbackInfo ci) {
        if (Guests.onlyLooks(player.getUUID())) {
            player.connection.send(new ClientboundBlockUpdatePacket(level, pos));
            ci.cancel();
        }
    }

    @Inject(method = {"useItem", "useItemOn"}, at = @At("HEAD"), cancellable = true)
    private void piclient$useNothing(CallbackInfoReturnable<InteractionResult> cir) {
        if (Guests.onlyLooks(player.getUUID())) {
            player.containerMenu.sendAllDataToRemote(); // the guest's game thinks it was used up
            cir.setReturnValue(InteractionResult.FAIL);
        }
    }
}
