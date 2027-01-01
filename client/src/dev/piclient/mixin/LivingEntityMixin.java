package dev.piclient.mixin;

import dev.piclient.FreeLook;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

@Mixin(LivingEntity.class)
abstract class LivingEntityMixin {
    /** The push forward when you jump while sprinting. */
    @ModifyArg(method = "jumpFromGround", at = @At(value = "INVOKE", target = "Lnet/minecraft/world/entity/LivingEntity;addDeltaMovement(Lnet/minecraft/world/phys/Vec3;)V"))
    private Vec3 piclient$whereYouLook(Vec3 push) {
        return FreeLook.turned(this) ? new Vec3(-push.x, push.y, -push.z) : push;
    }
}
