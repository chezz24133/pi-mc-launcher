package dev.piclient.mixin;

import dev.piclient.Lobby;
import net.minecraft.client.gui.components.LogoRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The lobby has players where the logo would be. */
@Mixin(LogoRenderer.class)
abstract class LogoRendererMixin {
    @Inject(method = {"renderLogo", "extractRenderState"}, at = @At("HEAD"), cancellable = true)
    private void piclient$noLogo(CallbackInfo ci) {
        if (Lobby.open()) {
            ci.cancel();
        }
    }
}
