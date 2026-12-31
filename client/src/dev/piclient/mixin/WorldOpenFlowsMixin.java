package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import dev.piclient.Backstage;
import java.util.function.BooleanSupplier;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.worldselection.WorldOpenFlows;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(WorldOpenFlows.class)
abstract class WorldOpenFlowsMixin {
    @Inject(method = "openWorld", at = @At("HEAD"))
    private void piclient$another(CallbackInfo ci) {
        Backstage.leave(Minecraft.getInstance(), true);
    }

    /** Backstage reads a world on a thread of its own, which must not do the work of the game's. */
    @WrapOperation(method = "loadWorldDataBlocking", at = @At(value = "INVOKE", target = "Lnet/minecraft/client/Minecraft;managedBlock(Ljava/util/function/BooleanSupplier;)V"))
    private void piclient$onlyWait(Minecraft mc, BooleanSupplier done, Operation<Void> original) {
        if (mc.isSameThread()) {
            original.call(mc, done);
            return;
        }
        while (!done.getAsBoolean()) {
            try {
                Thread.sleep(5);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                return;
            }
        }
    }
}
