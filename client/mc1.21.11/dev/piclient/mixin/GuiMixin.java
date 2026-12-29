package dev.piclient.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import dev.piclient.Canvas;
import dev.piclient.Crosshair;
import dev.piclient.Feature;
import net.minecraft.client.gui.Gui;
import net.minecraft.client.gui.GuiGraphics;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Gui.class)
abstract class GuiMixin {
    @Unique
    private static final String CROSSHAIR = "Lnet/minecraft/client/gui/GuiGraphics;blitSprite(Lcom/mojang/blaze3d/pipeline/RenderPipeline;Lnet/minecraft/resources/Identifier;IIII)V";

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

    @Inject(method = "renderCrosshair", at = @At(value = "INVOKE", ordinal = 0, target = CROSSHAIR))
    private void piclient$ownCrosshair(CallbackInfo ci, @Local(argsOnly = true) GuiGraphics graphics) {
        if (Feature.CROSSHAIR.on()) {
            Crosshair.draw(new Canvas(graphics));
        }
    }

    /** Off the screen, so that the attack meter and everything else around it stay. */
    @ModifyArg(method = "renderCrosshair", index = 2, at = @At(value = "INVOKE", ordinal = 0, target = CROSSHAIR))
    private int piclient$noCrosshair(int x) {
        return Feature.CROSSHAIR.on() ? -1000 : x;
    }

    // Only pumpkins and powder snow use this
    @Inject(method = "renderTextureOverlay", at = @At("HEAD"), cancellable = true)
    private void piclient$noOverlay(CallbackInfo ci) {
        if (Feature.NO_OVERLAYS.on()) {
            ci.cancel();
        }
    }

    @Inject(method = "renderPortalOverlay", at = @At("HEAD"), cancellable = true)
    private void piclient$noPortal(CallbackInfo ci) {
        if (Feature.NO_PORTAL.on()) {
            ci.cancel();
        }
    }
}
