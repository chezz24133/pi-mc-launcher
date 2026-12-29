package dev.piclient.mixin;

import dev.piclient.Compat;
import dev.piclient.FriendsScreen;
import dev.piclient.HostedWorld;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.multiplayer.JoinMultiplayerScreen;
import net.minecraft.client.gui.screens.multiplayer.ServerSelectionList;
import net.minecraft.network.chat.Component;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(JoinMultiplayerScreen.class)
abstract class JoinMultiplayerScreenMixin extends Screen {
    @Shadow
    protected ServerSelectionList serverSelectionList;

    private JoinMultiplayerScreenMixin(Component title) {
        super(title);
    }

    @Inject(method = "init", at = @At("TAIL"))
    private void piclient$addButton(CallbackInfo ci) {
        Button button = Button.builder(Component.literal("Pi Friends"), b -> Compat.setScreen(minecraft, new FriendsScreen())).build();
        button.setWidth(70);
        button.setPosition(4, 4);
        addRenderableWidget(button);
    }

    @Inject(method = "tick", at = @At("TAIL"))
    private void piclient$showWorlds(CallbackInfo ci) {
        if (serverSelectionList != null) {
            ((HostedWorld.Shelf) serverSelectionList).piclient$update();
        }
    }
}
