package dev.piclient.mixin;

import dev.piclient.Enter;
import net.minecraft.client.gui.screens.LevelLoadingScreen;
import net.minecraft.client.multiplayer.LevelLoadTracker;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Stays until the camera has arrived. What it looks like then is in LoadingPictureMixin. */
@Mixin(LevelLoadingScreen.class)
abstract class LevelLoadingScreenMixin {
    @Shadow
    private LevelLoadTracker loadTracker;

    @Inject(method = "tick", at = @At("HEAD"), cancellable = true)
    private void piclient$wait(CallbackInfo ci) {
        if (Enter.holds(loadTracker.isLevelReady())) {
            ci.cancel();
        }
    }
}
