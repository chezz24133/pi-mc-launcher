package dev.piclient.mixin;

import dev.piclient.Emotes;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;

@Mixin(AvatarRenderState.class)
abstract class AvatarRenderStateMixin implements Emotes.Holder {
    @Unique
    private Emotes.Look piclient$look;

    @Override
    public Emotes.Look piclient$look() {
        return piclient$look;
    }

    @Override
    public void piclient$look(Emotes.Look look) {
        piclient$look = look;
    }
}
