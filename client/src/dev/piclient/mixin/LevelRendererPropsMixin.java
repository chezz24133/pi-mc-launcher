package dev.piclient.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import com.mojang.blaze3d.vertex.PoseStack;
import dev.piclient.Props;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.LevelRenderer;
import net.minecraft.client.renderer.SubmitNodeCollector;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(LevelRenderer.class)
abstract class LevelRendererPropsMixin {
    @Inject(method = "submitEntities", at = @At("TAIL"))
    private void piclient$props(CallbackInfo ci, @Local(argsOnly = true) PoseStack stack, @Local(argsOnly = true) SubmitNodeCollector out) {
        Props.submit(Minecraft.getInstance(), stack, out);
    }
}
