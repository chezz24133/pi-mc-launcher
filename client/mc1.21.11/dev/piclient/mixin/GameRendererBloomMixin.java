package dev.piclient.mixin;

import com.mojang.blaze3d.resource.CrossFrameResourcePool;
import dev.piclient.Compat;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.GameRenderer;
import net.minecraft.client.renderer.LevelTargetBundle;
import net.minecraft.client.renderer.PostChain;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(GameRenderer.class)
abstract class GameRendererBloomMixin {
    @Shadow
    @Final
    private Minecraft minecraft;

    @Shadow
    @Final
    private CrossFrameResourcePool resourcePool;

    @SuppressWarnings("deprecation") // the game itself calls it here
    @Inject(method = "render", at = @At(value = "INVOKE", shift = At.Shift.AFTER,
            target = "Lnet/minecraft/client/renderer/LevelRenderer;doEntityOutline()V"))
    private void piclient$bloom(CallbackInfo ci) {
        if (Compat.bloom != null) {
            PostChain chain = minecraft.getShaderManager().getPostChain(Compat.bloom, LevelTargetBundle.MAIN_TARGETS);
            if (chain != null) {
                chain.process(minecraft.getMainRenderTarget(), resourcePool);
            }
        }
    }
}
