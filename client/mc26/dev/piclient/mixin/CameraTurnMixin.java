package dev.piclient.mixin;

import dev.piclient.View;
import net.minecraft.client.Camera;
import org.joml.Quaternionf;
import org.joml.Vector3f;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Camera.class)
abstract class CameraTurnMixin {
    @Shadow @Final private Quaternionf rotation;
    @Shadow @Final private Vector3f up;
    @Shadow @Final private Vector3f left;

    @ModifyArg(method = "alignWithEntity", index = 0, at = @At(value = "INVOKE", target = "Lnet/minecraft/client/Camera;setRotation(FF)V", ordinal = 0))
    private float piclient$yawInCart(float yaw) {
        return View.yaw(yaw);
    }

    @ModifyArg(method = "alignWithEntity", index = 1, at = @At(value = "INVOKE", target = "Lnet/minecraft/client/Camera;setRotation(FF)V", ordinal = 0))
    private float piclient$pitchInCart(float pitch) {
        return View.pitch(pitch);
    }

    @ModifyArg(method = "alignWithEntity", index = 0, at = @At(value = "INVOKE", target = "Lnet/minecraft/client/Camera;setRotation(FF)V", ordinal = 1))
    private float piclient$yaw(float yaw) {
        return View.yaw(yaw);
    }

    @ModifyArg(method = "alignWithEntity", index = 1, at = @At(value = "INVOKE", target = "Lnet/minecraft/client/Camera;setRotation(FF)V", ordinal = 1))
    private float piclient$pitch(float pitch) {
        return View.pitch(pitch);
    }

    @Inject(method = "alignWithEntity", at = @At("RETURN"))
    private void piclient$lean(float part, CallbackInfo ci) {
        float lean = View.frame(part);
        if (lean != 0) {
            rotation.rotateZ(lean);
            rotation.transform(up.set(0, 1, 0));
            rotation.transform(left.set(-1, 0, 0));
        }
    }
}
