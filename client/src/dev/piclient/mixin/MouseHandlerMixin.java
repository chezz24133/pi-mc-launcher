package dev.piclient.mixin;

import dev.piclient.Lobby;
import dev.piclient.PiClient;
import net.minecraft.client.MouseHandler;
import net.minecraft.client.input.MouseButtonInfo;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(MouseHandler.class)
abstract class MouseHandlerMixin {
    @Shadow
    private double xpos;
    @Shadow
    private double ypos;

    @Inject(method = "onMove", at = @At("RETURN"))
    private void piclient$moved(CallbackInfo ci) {
        Lobby.moved(xpos, ypos);
    }

    @Inject(method = "onButton", at = @At("HEAD"))
    private void piclient$pressed(long window, MouseButtonInfo button, int action, CallbackInfo ci) {
        Lobby.pressed(button.button(), action != 0);
    }

    @Inject(method = "onScroll", at = @At("HEAD"), cancellable = true)
    private void piclient$zoomLevel(long window, double x, double y, CallbackInfo ci) {
        if (PiClient.scrolled(y)) {
            ci.cancel();
        }
    }

    @ModifyArg(method = "turnPlayer", index = 0,
            at = @At(value = "INVOKE", target = "Lnet/minecraft/client/player/LocalPlayer;turn(DD)V"))
    private double piclient$slowX(double x) {
        return x / PiClient.zoom();
    }

    @ModifyArg(method = "turnPlayer", index = 1,
            at = @At(value = "INVOKE", target = "Lnet/minecraft/client/player/LocalPlayer;turn(DD)V"))
    private double piclient$slowY(double y) {
        return y / PiClient.zoom();
    }
}
