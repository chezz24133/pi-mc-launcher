package dev.piclient.mixin;

import dev.piclient.Emotes;
import dev.piclient.Face;
import dev.piclient.Lobby;
import java.util.List;
import net.minecraft.client.renderer.entity.state.AvatarRenderState;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;

@Mixin(AvatarRenderState.class)
abstract class AvatarRenderStateMixin implements Emotes.Holder {
    @Unique
    private Emotes.Look piclient$look;
    @Unique
    private Face.Look piclient$face;
    @Unique
    private List<Lobby.Actor> piclient$cast;
    @Unique
    private boolean piclient$solid;
    @Unique
    private Emotes.Twin piclient$twin;

    @Override
    public Emotes.Look piclient$look() {
        return piclient$look;
    }

    @Override
    public void piclient$look(Emotes.Look look) {
        piclient$look = look;
    }

    @Override
    public Face.Look piclient$face() {
        return piclient$face;
    }

    @Override
    public void piclient$face(Face.Look face) {
        piclient$face = face;
    }

    @Override
    public List<Lobby.Actor> piclient$cast() {
        return piclient$cast;
    }

    @Override
    public void piclient$cast(List<Lobby.Actor> cast) {
        piclient$cast = cast;
    }

    @Override
    public Emotes.Twin piclient$twin() {
        return piclient$twin;
    }

    @Override
    public void piclient$twin(Emotes.Twin twin) {
        piclient$twin = twin;
    }

    @Unique
    private boolean piclient$flat;

    @Override
    public boolean piclient$flat() {
        return piclient$flat;
    }

    @Override
    public void piclient$flat(boolean flat) {
        piclient$flat = flat;
    }

    @Override
    public boolean piclient$solid() {
        return piclient$solid;
    }

    @Override
    public void piclient$solid(boolean solid) {
        piclient$solid = solid;
    }
}
