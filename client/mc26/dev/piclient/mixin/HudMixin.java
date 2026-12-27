package dev.piclient.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import dev.piclient.Canvas;
import dev.piclient.Feature;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.Hud;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Hud.class)
abstract class HudMixin {
    // The arguments differ between 26.3 and 26.4, so only take the one that is always there
    @Inject(method = "extractRenderState", at = @At("TAIL"))
    private void piclient$draw(CallbackInfo ci, @Local(argsOnly = true) GuiGraphicsExtractor graphics) {
        dev.piclient.Hud.draw(new Canvas(graphics));
    }

    @Inject(method = "extractBossOverlay", at = @At("HEAD"), cancellable = true)
    private void piclient$noBossBar(CallbackInfo ci) {
        if (Feature.NO_BOSS_BAR.on()) {
            ci.cancel();
        }
    }

    @Inject(method = "extractScoreboardSidebar", at = @At("HEAD"), cancellable = true)
    private void piclient$noScoreboard(CallbackInfo ci) {
        if (Feature.NO_SCOREBOARD.on()) {
            ci.cancel();
        }
    }
}
