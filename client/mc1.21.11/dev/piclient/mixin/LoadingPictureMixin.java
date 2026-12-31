package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import dev.piclient.Canvas;
import dev.piclient.Enter;
import net.minecraft.client.gui.GuiGraphics;
import net.minecraft.client.gui.screens.LevelLoadingScreen;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The place of the title screen instead of a loading bar, while you go from there into its world. For 1.21.11. */
@Mixin(LevelLoadingScreen.class)
abstract class LoadingPictureMixin {
    @Inject(method = "render(Lnet/minecraft/client/gui/GuiGraphics;IIF)V", at = @At("HEAD"), cancellable = true)
    private void piclient$place(GuiGraphics g, int mouseX, int mouseY, float delta, CallbackInfo ci) {
        piclient$draw(g, ci);
    }

    @Unique
    private static void piclient$draw(GuiGraphics g, CallbackInfo ci) {
        if (Enter.on()) {
            Enter.draw(new Canvas(g));
            ci.cancel();
        }
    }

    @WrapOperation(method = "renderBackground", at = {
            @At(value = "INVOKE", target = "Lnet/minecraft/client/gui/screens/LevelLoadingScreen;renderBlurredBackground(Lnet/minecraft/client/gui/GuiGraphics;)V"),
            @At(value = "INVOKE", target = "Lnet/minecraft/client/gui/screens/LevelLoadingScreen;renderMenuBackground(Lnet/minecraft/client/gui/GuiGraphics;)V")})
    private void piclient$sharp(LevelLoadingScreen screen, GuiGraphics g, Operation<Void> original) {
        if (!Enter.on()) {
            original.call(screen, g);
        }
    }
}
