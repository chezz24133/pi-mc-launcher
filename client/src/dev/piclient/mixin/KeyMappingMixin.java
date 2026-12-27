package dev.piclient.mixin;

import com.mojang.blaze3d.platform.InputConstants;
import dev.piclient.PiClient;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(KeyMapping.class)
abstract class KeyMappingMixin {
    @Inject(method = "click", at = @At("HEAD"))
    private static void piclient$countClicks(InputConstants.Key key, CallbackInfo ci) {
        Minecraft mc = Minecraft.getInstance();
        if (mc.options.keyAttack.saveString().equals(key.getName())) {
            PiClient.clicked(true);
        } else if (mc.options.keyUse.saveString().equals(key.getName())) {
            PiClient.clicked(false);
        }
    }
}
