package dev.piclient.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import dev.piclient.Canvas;
import dev.piclient.Crosshair;
import dev.piclient.Feature;
import net.minecraft.client.gui.GuiGraphicsExtractor;
import net.minecraft.client.gui.Hud;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Hud.class)
abstract class HudMixin {
    // By name only: the type of the first argument differs between 26.3 and 26.4
    @Unique
    private static final String CROSSHAIR = "Lnet/minecraft/client/gui/GuiGraphicsExtractor;blitSprite";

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

    @Inject(method = "extractCrosshair", at = @At(value = "INVOKE", ordinal = 0, target = CROSSHAIR))
    private void piclient$ownCrosshair(CallbackInfo ci, @Local(argsOnly = true) GuiGraphicsExtractor graphics) {
        if (Feature.CROSSHAIR.on()) {
            Crosshair.draw(new Canvas(graphics));
        }
    }

    /** Off the screen, so that the attack meter and everything else around it stay. */
    @ModifyArg(method = "extractCrosshair", index = 2, at = @At(value = "INVOKE", ordinal = 0, target = CROSSHAIR))
    private int piclient$noCrosshair(int x) {
        return Feature.CROSSHAIR.on() ? -1000 : x;
    }

    // Only pumpkins and powder snow use this
    @Inject(method = "extractTextureOverlay", at = @At("HEAD"), cancellable = true)
    private void piclient$noOverlay(CallbackInfo ci) {
        if (Feature.NO_OVERLAYS.on()) {
            ci.cancel();
        }
    }

    @Inject(method = "extractPortalOverlay", at = @At("HEAD"), cancellable = true)
    private void piclient$noPortal(CallbackInfo ci) {
        if (Feature.NO_PORTAL.on()) {
            ci.cancel();
        }
    }
}
