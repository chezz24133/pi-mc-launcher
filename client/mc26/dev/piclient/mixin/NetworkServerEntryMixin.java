package dev.piclient.mixin;

import dev.piclient.HostedWorld;
import net.minecraft.client.gui.screens.multiplayer.ServerSelectionList;
import net.minecraft.network.chat.Component;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

@Mixin(ServerSelectionList.NetworkServerEntry.class)
abstract class NetworkServerEntryMixin {
    /** Instead of "LAN World". */
    @ModifyArg(method = "extractContent", index = 1, at = @At(value = "INVOKE", ordinal = 0,
            target = "Lnet/minecraft/client/gui/GuiGraphicsExtractor;text(Lnet/minecraft/client/gui/Font;Lnet/minecraft/network/chat/Component;III)V"))
    private Component piclient$header(Component header) {
        return (Object) this instanceof HostedWorld ? HostedWorld.HEADER : header;
    }
}
