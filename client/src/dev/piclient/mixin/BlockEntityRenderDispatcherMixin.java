package dev.piclient.mixin;

import com.llamalad7.mixinextras.sugar.Local;
import dev.piclient.Compat;
import dev.piclient.Feature;
import dev.piclient.PiClient;
import net.minecraft.client.Minecraft;
import net.minecraft.client.renderer.blockentity.BlockEntityRenderDispatcher;
import net.minecraft.client.renderer.blockentity.state.BlockEntityRenderState;
import net.minecraft.world.level.block.entity.BeaconBlockEntity;
import net.minecraft.world.level.block.entity.BlockEntity;
import net.minecraft.world.level.block.entity.TheEndPortalBlockEntity;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(BlockEntityRenderDispatcher.class)
abstract class BlockEntityRenderDispatcherMixin {
    // Portals would leave a hole and beacon beams are meant to be seen from afar
    @Inject(method = "tryExtractRenderState", at = @At("HEAD"), cancellable = true)
    private void piclient$hideFar(
            CallbackInfoReturnable<BlockEntityRenderState> cir, @Local(argsOnly = true) BlockEntity block) {
        if (!Feature.NEAR_BLOCKS.on() || block instanceof BeaconBlockEntity || block instanceof TheEndPortalBlockEntity) {
            return;
        }
        Vec3 camera = Compat.camera(Minecraft.getInstance()).position();
        if (PiClient.tooFar(Feature.NEAR_BLOCKS, block.getBlockPos().distToCenterSqr(camera), 32)) {
            cir.setReturnValue(null);
        }
    }
}
