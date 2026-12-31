package dev.piclient.mixin;

import dev.piclient.Lobby;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Essential hangs a red label about its sales below its own player, which isn't in the lobby. */
@Pseudo
@Mixin(targets = "gg.essential.gui.menu.LeftSideBar", remap = false)
abstract class EssentialSaleMixin {
    @Inject(method = "currentSale$lambda$0", at = @At("HEAD"), cancellable = true, remap = false)
    private static void piclient$noSale(CallbackInfoReturnable<Object> cir) {
        if (Lobby.noSale()) {
            cir.setReturnValue(null);
        }
    }
}
