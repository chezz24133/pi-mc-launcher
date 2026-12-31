package dev.piclient.mixin;

import dev.piclient.Lobby;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Pseudo;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The mod Essential puts a player of its own on the title screen. In the lobby you are there already. */
@Pseudo
@Mixin(targets = "gg.essential.handlers.PauseMenuDisplay", remap = false)
abstract class EssentialMenuMixin {
    @Inject(method = "drawScreen", at = @At("RETURN"), remap = false)
    private void piclient$onePlayer(CallbackInfo ci) {
        Lobby.essential(this);
    }
}
