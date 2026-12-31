package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import dev.piclient.Canvas;
import dev.piclient.Enter;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.screens.LevelLoadingScreen;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The place of the title screen instead of a loading bar, while you go from there into its world. For 26.3 and 26.4. */
@Mixin(LevelLoadingScreen.class)
abstract class LoadingPictureMixin {
    @Inject(method = "extractRenderState(Lnet/minecraft/client/gui/GuiGraphicsExtractor;IIF)V", at = @At("HEAD"), cancellable = true)
    private void piclient$place(GuiGraphicsExtractor g, int mouseX, int mouseY, float delta, CallbackInfo ci) {
        piclient$draw(g, ci);
    }

    @Inject(method = "extractRenderState(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V", at = @At("HEAD"), cancellable = true)
    private void piclient$placeIn26_4(GuiGraphicsExtractor g, CallbackInfo ci) {
        piclient$draw(g, ci);
    }

    @Unique
    private static void piclient$draw(GuiGraphicsExtractor g, CallbackInfo ci) {
        if (Enter.on()) {
            Enter.draw(new Canvas(g));
            ci.cancel();
        }
    }

    @WrapOperation(method = "extractBackground", at = {
            @At(value = "INVOKE", target = "Lnet/minecraft/client/gui/screens/LevelLoadingScreen;extractBlurredBackground(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V"),
            @At(value = "INVOKE", target = "Lnet/minecraft/client/gui/screens/LevelLoadingScreen;extractMenuBackground(Lnet/minecraft/client/gui/GuiGraphicsExtractor;)V")})
    private void piclient$sharp(LevelLoadingScreen screen, GuiGraphicsExtractor g, Operation<Void> original) {
        if (!Enter.on()) {
            original.call(screen, g);
        }
    }
}
