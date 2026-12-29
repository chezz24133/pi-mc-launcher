package dev.piclient.mixin;

import dev.piclient.Compat;
import dev.piclient.FriendsScreen;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.network.chat.Component;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(TitleScreen.class)
abstract class TitleScreenMixin extends Screen {
    private TitleScreenMixin(Component title) {
        super(title);
    }

    @Inject(method = "init", at = @At("TAIL"))
    private void piclient$addButton(CallbackInfo ci) {
        Button button = Button.builder(Component.literal("Pi Friends"), b -> Compat.setScreen(minecraft, new FriendsScreen())).build();
        button.setWidth(70);
        button.setPosition(4, 4);
        addRenderableWidget(button);
    }
}
