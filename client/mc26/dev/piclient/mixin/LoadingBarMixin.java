package dev.piclient.mixin;

import dev.piclient.Canvas;
import dev.piclient.Feature;
import dev.piclient.Loading;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.LoadingOverlay;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The bar is drawn last, and until everything has faded into the background. So the whole screen can be drawn there. */
@Mixin(LoadingOverlay.class)
abstract class LoadingBarMixin {
    @Shadow
    private float currentProgress;
    @Shadow
    private long fadeInStart;
    @Shadow
    @Final
    private boolean fadeIn;

    @Inject(method = "extractProgressBar", at = @At("HEAD"), cancellable = true)
    private void piclient$screen(GuiGraphicsExtractor g, int x1, int y1, int x2, int y2, float seen, CallbackInfo ci) {
        if (Feature.LOADING.on()) {
            float came = fadeIn ? Math.clamp((System.nanoTime() / 1_000_000 - fadeInStart) / 500f, 0, 1) : 1;
            Loading.draw(new Canvas(g), seen < 1 ? 1 : currentProgress, seen * came); // it goes when all is done, before the bar is full
            ci.cancel();
        }
    }
}
