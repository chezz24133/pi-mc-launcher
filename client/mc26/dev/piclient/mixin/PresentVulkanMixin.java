package dev.piclient.mixin;

import com.mojang.renderpearl.api.textures.GpuTextureView;
import com.mojang.renderpearl.backend.api.CommandEncoderBackend;
import com.mojang.renderpearl.backend.vulkan.VulkanGpuSurface;
import dev.piclient.Fullscreen;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The same as {@link PresentMixin} for Vulkan. The picture is upside down there, so the window's height is where it begins. */
@Mixin(value = VulkanGpuSurface.class, remap = false)
abstract class PresentVulkanMixin {
    private static final String X = "Lorg/lwjgl/vulkan/VkOffset3D$Buffer;x(I)Lorg/lwjgl/vulkan/VkOffset3D$Buffer;";
    private static final String Y = "Lorg/lwjgl/vulkan/VkOffset3D$Buffer;y(I)Lorg/lwjgl/vulkan/VkOffset3D$Buffer;";

    @Shadow
    private int swapchainWidth;

    @Shadow
    private int swapchainHeight;

    @Inject(method = "blitFromTexture", at = @At("HEAD"))
    private void piclient$sizes(CommandEncoderBackend encoder, GpuTextureView picture, CallbackInfo ci) {
        Fullscreen.present(picture.getWidth(0), picture.getHeight(0), swapchainWidth, swapchainHeight);
    }

    @ModifyArg(method = "blitFromTexture", at = @At(value = "INVOKE", target = X, ordinal = 1))
    private int piclient$fromWidth(int usual) {
        return Fullscreen.fromWidth(usual);
    }

    @ModifyArg(method = "blitFromTexture", at = @At(value = "INVOKE", target = X, ordinal = 3))
    private int piclient$toWidth(int usual) {
        return Fullscreen.toWidth(usual);
    }

    @ModifyArg(method = "blitFromTexture", at = @At(value = "INVOKE", target = Y, ordinal = 1))
    private int piclient$fromHeight(int usual) {
        return Fullscreen.fromHeight(usual);
    }

    @ModifyArg(method = "blitFromTexture", at = @At(value = "INVOKE", target = Y, ordinal = 2))
    private int piclient$toHeight(int usual) {
        return Fullscreen.toHeight(usual);
    }

    @ModifyArg(method = "blitFromTexture", index = 6,
            at = @At(value = "INVOKE", target = "Lorg/lwjgl/vulkan/VK12;vkCmdBlitImage(Lorg/lwjgl/vulkan/VkCommandBuffer;JIJILorg/lwjgl/vulkan/VkImageBlit$Buffer;I)V"))
    private int piclient$filter(int usual) {
        return Fullscreen.filter(usual, 1); // VK_FILTER_LINEAR
    }
}
