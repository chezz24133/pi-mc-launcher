package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.ModifyExpressionValue;
import dev.piclient.Feature;
import dev.piclient.Loading;
import net.minecraft.client.gui.screens.LoadingOverlay;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/** The game still decides when its loading screen comes and goes. Only the red and the logo are gone. */
@Mixin(LoadingOverlay.class)
abstract class LoadingOverlayMixin {
    @ModifyExpressionValue(method = {"render", "extractRenderState"}, at = @At(value = "INVOKE", target = "Ljava/util/function/IntSupplier;getAsInt()I", remap = false))
    private int piclient$back(int color) {
        return Feature.LOADING.on() ? Loading.BACK : color;
    }

    /** How the logo is tinted. */
    @ModifyExpressionValue(method = {"render", "extractRenderState"}, at = @At(value = "INVOKE", target = "Lnet/minecraft/util/ARGB;white(F)I"))
    private int piclient$noLogo(int color) {
        return Feature.LOADING.on() ? 0 : color;
    }
}
