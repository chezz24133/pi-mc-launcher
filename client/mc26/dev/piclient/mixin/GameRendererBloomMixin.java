package dev.piclient.mixin;

import dev.piclient.Compat;
import java.util.List;
import net.minecraft.client.renderer.GameRenderer;
import net.minecraft.resources.Identifier;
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
    private List<Identifier> requestedPostEffects;

    // Minecraft fills this list again for each frame, runs what is in it, and skips what this graphics chip can't do
    @Inject(method = "update", at = @At("RETURN"))
    private void piclient$bloom(CallbackInfo ci) {
        if (Compat.bloom != null && !requestedPostEffects.contains(Compat.bloom)) {
            requestedPostEffects.add(Compat.bloom);
        }
    }
}
