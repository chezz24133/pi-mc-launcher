package dev.piclient.mixin;

import dev.piclient.Backstage;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.worldselection.SelectWorldScreen;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** The world behind the title screen would be in use there. */
@Mixin(SelectWorldScreen.class)
abstract class SelectWorldScreenMixin {
    @Inject(method = "init", at = @At("HEAD"))
    private void piclient$free(CallbackInfo ci) {
        Backstage.leave(Minecraft.getInstance(), true);
    }
}
