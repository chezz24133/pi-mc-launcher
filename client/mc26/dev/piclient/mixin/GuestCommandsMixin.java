package dev.piclient.mixin;

import dev.piclient.Guests;
import net.minecraft.client.server.IntegratedServer;
import net.minecraft.server.permissions.LevelBasedPermissionSet;
import net.minecraft.server.players.NameAndId;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Operators of a hosted world. Nothing of it is saved with the world. */
@Mixin(IntegratedServer.class)
abstract class GuestCommandsMixin {
    @Inject(method = "getProfilePermissions", at = @At("HEAD"), cancellable = true)
    private void piclient$operator(NameAndId player, CallbackInfoReturnable<LevelBasedPermissionSet> cir) {
        if (Guests.commands(player.id())) {
            cir.setReturnValue(LevelBasedPermissionSet.GAMEMASTER);
        }
    }
}
