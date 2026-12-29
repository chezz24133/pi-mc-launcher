package dev.piclient.mixin;

import dev.piclient.PiClient;
import net.minecraft.client.KeyboardHandler;
import net.minecraft.client.Minecraft;
import net.minecraft.client.input.KeyEvent;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(KeyboardHandler.class)
abstract class KeyboardHandlerMixin {
    private static final int RELEASE = 0;
    private static final int REPEAT = 2;

    @Inject(method = "keyPress", at = @At("HEAD"), cancellable = true)
    private void piclient$menuKey(long window, int action, KeyEvent event, CallbackInfo ci) {
        if (action != RELEASE && PiClient.menuKeyPressed(Minecraft.getInstance(), event.key(), action == REPEAT)) {
            ci.cancel();
        } else if (action != RELEASE && action != REPEAT) {
            PiClient.keyPressed(Minecraft.getInstance(), event.key());
        }
    }
}
