package dev.piclient.mixin;

import dev.piclient.View;
import net.minecraft.client.Camera;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

/** See also CameraTurnMixin, which there are two of: the method has another name in Minecraft 1.21.11 and in 26. */
@Mixin(Camera.class)
abstract class CameraViewMixin {
    @ModifyVariable(method = "getMaxZoom", at = @At("HEAD"), argsOnly = true)
    private float piclient$far(float blocks) {
        return View.far(blocks);
    }
}
