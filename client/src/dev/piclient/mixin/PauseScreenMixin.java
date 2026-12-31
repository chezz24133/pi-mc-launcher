package dev.piclient.mixin;

import dev.piclient.Capture;
import dev.piclient.Compat;
import dev.piclient.EmoteScreen;
import dev.piclient.Friends;
import dev.piclient.FriendsScreen;
import dev.piclient.MenuScreen;
import net.minecraft.client.gui.components.Button;
import net.minecraft.client.gui.screens.PauseScreen;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.network.chat.Component;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** A way in that still works when another mod has taken the menu key. */
@Mixin(PauseScreen.class)
abstract class PauseScreenMixin extends Screen {
    @Shadow
    @Final
    private boolean showPauseMenu;

    @Unique
    private Button piclient$capture;

    private PauseScreenMixin(Component title) {
        super(title);
    }

    @Inject(method = "init", at = @At("TAIL"))
    private void piclient$addButton(CallbackInfo ci) {
        if (showPauseMenu) {
            Button button = Button.builder(Component.literal("Pi Client"), b -> Compat.setScreen(minecraft, new MenuScreen())).build();
            button.setWidth(70);
            button.setPosition(4, height - 24);
            addRenderableWidget(button);
            int waiting = Friends.waiting();
            String title = waiting > 0 ? "Pi Friends (" + waiting + ")" : "Pi Friends";
            Button friends = Button.builder(Component.literal(title), b -> Compat.setScreen(minecraft, new FriendsScreen())).build();
            friends.setWidth(80);
            friends.setPosition(78, height - 24);
            addRenderableWidget(friends);
            Button emotes = Button.builder(Component.literal("Emotes"), b -> Compat.setScreen(minecraft, new EmoteScreen())).build();
            emotes.setWidth(60);
            emotes.setPosition(162, height - 24);
            addRenderableWidget(emotes);
            piclient$capture = Button.builder(Component.literal(Capture.label()), b -> Capture.start(minecraft)).build();
            piclient$capture.setWidth(100);
            piclient$capture.setPosition(4, height - 48);
            addRenderableWidget(piclient$capture);
        }
    }

    /** Says how far it is. */
    @Inject(method = {"render", "extractRenderState"}, at = @At("HEAD"))
    private void piclient$label(CallbackInfo ci) {
        if (piclient$capture != null) {
            piclient$capture.setMessage(Component.literal(Capture.label()));
        }
    }
}
