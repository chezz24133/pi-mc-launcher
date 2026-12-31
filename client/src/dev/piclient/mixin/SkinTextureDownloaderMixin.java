package dev.piclient.mixin;

import com.mojang.blaze3d.platform.NativeImage;
import dev.piclient.Faces;
import net.minecraft.client.renderer.texture.SkinTextureDownloader;
import net.minecraft.core.ClientAsset;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(SkinTextureDownloader.class)
abstract class SkinTextureDownloaderMixin {
    @Inject(method = "registerTextureInManager", at = @At("HEAD"))
    private void piclient$look(ClientAsset.Texture texture, NativeImage image, CallbackInfoReturnable<?> cir) {
        Faces.loaded(texture.texturePath(), image);
    }
}
