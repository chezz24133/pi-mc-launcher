package dev.piclient.mixin;

import dev.piclient.Added;
import dev.piclient.Monitor;
import dev.piclient.PiClient;
import dev.piclient.Settings;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(Minecraft.class)
abstract class MinecraftMixin {
    @Inject(method = "<init>", at = @At("TAIL"))
    private void piclient$load(CallbackInfo ci) {
        Settings.load();
        Added.load();
    }

    @Inject(method = "runTick", at = @At("HEAD"))
    private void piclient$frame(CallbackInfo ci) {
        Monitor.frame();
    }

    @Inject(method = "tick", at = @At("TAIL"))
    private void piclient$tick(CallbackInfo ci) {
        PiClient.tick((Minecraft) (Object) this);
    }
}
