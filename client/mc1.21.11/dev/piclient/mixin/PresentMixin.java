package dev.piclient.mixin;

import com.mojang.blaze3d.textures.GpuTextureView;
import com.mojang.blaze3d.opengl.GlCommandEncoder;
import dev.piclient.Fullscreen;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The copy to the window, which the game always makes in the size of the picture. See {@link Fullscreen}. */
@Mixin(GlCommandEncoder.class)
abstract class PresentMixin {
    private static final String COPY = "Lcom/mojang/blaze3d/opengl/DirectStateAccess;blitFrameBuffers(IIIIIIIIIIII)V";

    @Inject(method = "presentTexture", at = @At("HEAD"))
    private void piclient$sizes(GpuTextureView picture, CallbackInfo ci) {
        Fullscreen.present(picture.getWidth(0), picture.getHeight(0), Fullscreen.windowWidth, Fullscreen.windowHeight);
    }

    @ModifyArg(method = "presentTexture", index = 4, at = @At(value = "INVOKE", target = COPY))
    private int piclient$fromWidth(int usual) {
        return Fullscreen.fromWidth(usual);
    }

    @ModifyArg(method = "presentTexture", index = 5, at = @At(value = "INVOKE", target = COPY))
    private int piclient$fromHeight(int usual) {
        return Fullscreen.fromHeight(usual);
    }

    @ModifyArg(method = "presentTexture", index = 7, at = @At(value = "INVOKE", target = COPY))
    private int piclient$bottom(int usual) {
        return Fullscreen.bottom(usual);
    }

    @ModifyArg(method = "presentTexture", index = 8, at = @At(value = "INVOKE", target = COPY))
    private int piclient$toWidth(int usual) {
        return Fullscreen.toWidth(usual);
    }

    @ModifyArg(method = "presentTexture", index = 9, at = @At(value = "INVOKE", target = COPY))
    private int piclient$toHeight(int usual) {
        return Fullscreen.toHeight(usual);
    }

    @ModifyArg(method = "presentTexture", index = 11, at = @At(value = "INVOKE", target = COPY))
    private int piclient$filter(int usual) {
        return Fullscreen.filter(usual, Fullscreen.SMOOTH);
    }
}
