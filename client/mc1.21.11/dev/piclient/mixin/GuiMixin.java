package dev.piclient.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import dev.piclient.Canvas;
import dev.piclient.Feature;
import net.minecraft.client.gui.Gui;
import net.minecraft.client.gui.GuiGraphics;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Gui.class)
abstract class GuiMixin {
    @Inject(method = "render", at = @At("TAIL"))
    private void piclient$draw(CallbackInfo ci, @Local(argsOnly = true) GuiGraphics graphics) {
        dev.piclient.Hud.draw(new Canvas(graphics));
    }

    @Inject(method = "renderBossOverlay", at = @At("HEAD"), cancellable = true)
    private void piclient$noBossBar(CallbackInfo ci) {
        if (Feature.NO_BOSS_BAR.on()) {
            ci.cancel();
        }
    }

    @Inject(method = "renderScoreboardSidebar", at = @At("HEAD"), cancellable = true)
    private void piclient$noScoreboard(CallbackInfo ci) {
        if (Feature.NO_SCOREBOARD.on()) {
            ci.cancel();
        }
    }
}
