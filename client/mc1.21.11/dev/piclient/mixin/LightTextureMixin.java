package dev.piclient.mixin;

import dev.piclient.Feature;
import net.minecraft.client.renderer.LightTexture;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

@Mixin(LightTexture.class)
abstract class LightTextureMixin {
    private static final String PUT_FLOAT =
            "Lcom/mojang/blaze3d/buffers/Std140Builder;putFloat(F)Lcom/mojang/blaze3d/buffers/Std140Builder;";

    @ModifyArg(method = "updateLightTexture", at = @At(value = "INVOKE", target = PUT_FLOAT, ordinal = 3))
    private float piclient$nightVision(float value) {
        return Feature.FULLBRIGHT.on() ? 1f : value;
    }

    @ModifyArg(method = "updateLightTexture", at = @At(value = "INVOKE", target = PUT_FLOAT, ordinal = 4))
    private float piclient$darkness(float value) {
        return Feature.FULLBRIGHT.on() ? 0f : value;
    }
}
