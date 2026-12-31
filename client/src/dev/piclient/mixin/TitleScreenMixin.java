package dev.piclient.mixin;

import dev.piclient.Compat;
import dev.piclient.FriendsScreen;
import dev.piclient.Lobby;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.components.SplashRenderer;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.client.gui.screens.TitleScreen;
import net.minecraft.client.input.MouseButtonEvent;
import net.minecraft.network.chat.Component;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/** Stays the game's own title screen, so that other mods still find it and can add their buttons. */
@Mixin(TitleScreen.class)
abstract class TitleScreenMixin extends Screen {
    @Shadow
    private SplashRenderer splash;

    private TitleScreenMixin(Component title) {
        super(title);
    }

    @Inject(method = "init", at = @At("TAIL"))
    private void piclient$addButtons(CallbackInfo ci) {
        if (Lobby.on()) {
            splash = null;
            Lobby.buttons(minecraft).forEach(this::addRenderableWidget);
            return;
        }
        Button button = Button.builder(Component.literal("Pi Friends"), b -> Compat.setScreen(minecraft, new FriendsScreen())).build();
        button.setWidth(70);
        button.setPosition(4, 4);
        addRenderableWidget(button);
    }

    @Inject(method = {"render", "extractRenderState"}, at = @At("HEAD"))
    private void piclient$arrange(CallbackInfo ci) {
        Lobby.ready(this);
    }

    /** The marks next to the Realms button. It is somewhere else now. */
    @Inject(method = "realmsNotificationsEnabled", at = @At("HEAD"), cancellable = true)
    private void piclient$noMarks(CallbackInfoReturnable<Boolean> cir) {
        if (Lobby.on()) {
            cir.setReturnValue(false);
        }
    }

    @Inject(method = "mouseClicked", at = @At("HEAD"), cancellable = true)
    private void piclient$grab(MouseButtonEvent event, boolean twice, CallbackInfoReturnable<Boolean> cir) {
        if (Lobby.on() && Lobby.clicked(this, event.x(), event.y(), event.button())) {
            cir.setReturnValue(true);
        }
    }
}
