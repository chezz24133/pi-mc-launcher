package dev.piclient.mixin;

import dev.piclient.Film;
import dev.piclient.Props;
import net.minecraft.client.Camera;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Camera.class)
abstract class CameraFilmMixin {
    @Shadow
    protected abstract void setRotation(float yaw, float pitch);

    @Shadow
    protected abstract void setPosition(Vec3 at);

    @Inject(method = "alignWithEntity", at = @At("TAIL"))
    private void piclient$film(CallbackInfo ci) {
        if (Film.filming()) {
            Props.look((at, yaw, pitch) -> {
                setRotation(yaw, pitch);
                setPosition(at);
            });
        }
    }
}
