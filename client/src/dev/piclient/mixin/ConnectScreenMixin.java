package dev.piclient.mixin;

import dev.piclient.Backstage;
import dev.piclient.ServerMods;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.screens.ConnectScreen;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.multiplayer.ServerData;
import net.minecraft.client.multiplayer.TransferState;
import net.minecraft.client.multiplayer.resolver.ServerAddress;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(ConnectScreen.class)
abstract class ConnectScreenMixin {
    @Inject(method = "startConnecting", at = @At("HEAD"))
    private static void piclient$remember(Screen parent, Minecraft mc, ServerAddress address, ServerData data, boolean quickPlay,
            TransferState transfer, CallbackInfo ci) {
        Backstage.leave(mc, true);
        ServerMods.connecting(data.ip);
    }
}
