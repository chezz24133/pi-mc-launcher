package dev.piclient.mixin;

import com.mojang.blaze3d.platform.FramerateLimitTracker;
import dev.piclient.Feature;
import dev.piclient.Film;
import dev.piclient.FrameLimit;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(FramerateLimitTracker.class)
abstract class FramerateLimitTrackerMixin {
    @Inject(method = "getFramerateLimit", at = @At("RETURN"), cancellable = true)
    private void piclient$slowInBackground(CallbackInfoReturnable<Integer> cir) {
        if (FrameLimit.lifted() || Film.filming()) {
            cir.setReturnValue(260); // means unlimited
            return;
        }
        Minecraft mc = Minecraft.getInstance();
        if (Feature.IDLE_FPS.on() && mc.level != null && !mc.isWindowActive()) {
            cir.setReturnValue(Math.min(cir.getReturnValue(), 10));
        }
    }
}
