package dev.piclient.mixin;

import dev.piclient.FreeLook;
import dev.piclient.View;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyVariable;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Entity.class)
abstract class EntityMixin {
    @Shadow private float xRot;
    @Shadow public float xRotO;
    @Shadow public float yRotO;
    @Shadow private Entity vehicle;

    @Shadow public abstract float getYRot();

    @Shadow public abstract void setYRot(float yaw);

    @Inject(method = "turn", at = @At("HEAD"), cancellable = true)
    private void piclient$allTheWay(double x, double y, CallbackInfo ci) {
        if (View.around(this)) {
            View.turn(x, y);
            ci.cancel();
            return;
        }
        if (!FreeLook.on(this)) {
            return;
        }
        ci.cancel();
        float down = (float) y * 0.15f;
        float right = (float) x * 0.15f * (FreeLook.over(xRot) ? -1 : 1); // upside down, the world turns the other way
        float before = xRot + down;
        float after = before > 180 ? before - 360 : before < -180 ? before + 360 : before;
        float around = after - before;
        xRot = after;
        xRotO += down + around;
        if ((Object) this instanceof LocalPlayer me) { // the hand follows the view a bit later, and must not go around too
            me.xBob += around;
            me.xBobO += around;
        }
        setYRot(getYRot() + right);
        yRotO += right;
        if (vehicle != null) {
            vehicle.onPassengerTurned((Entity) (Object) this);
        }
    }

    @ModifyVariable(method = "moveRelative", at = @At("HEAD"), argsOnly = true)
    private Vec3 piclient$whereYouLook(Vec3 way) {
        return FreeLook.turned(this) ? new Vec3(way.x, way.y, -way.z) : way;
    }
}
