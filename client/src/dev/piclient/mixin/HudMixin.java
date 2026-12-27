package dev.piclient.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.Hud;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Hud.class)
abstract class HudMixin {
    // The arguments differ between Minecraft versions, so only take the one that is always there
    @Inject(method = "extractRenderState", at = @At("TAIL"))
    private void piclient$draw(CallbackInfo ci, @Local(argsOnly = true) GuiGraphicsExtractor graphics) {
        dev.piclient.Hud.draw(graphics);
    }
}
