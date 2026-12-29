package dev.piclient.mixin;

import dev.piclient.Feature;
import dev.piclient.Settings;
import net.minecraft.client.renderer.LevelRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

@Mixin(LevelRenderer.class)
abstract class LevelRendererOutlineMixin {
    @ModifyVariable(method = "submitHitOutline", at = @At("HEAD"), argsOnly = true)
    private int piclient$outlineColor(int color) {
        return Feature.BLOCK_OUTLINE.on() ? Settings.theme.accent() : color;
    }
}
