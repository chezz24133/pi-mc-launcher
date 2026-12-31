package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.ModifyReturnValue;
import dev.piclient.MiniWorld;
import java.util.concurrent.CompletableFuture;
import net.minecraft.world.level.chunk.ChunkAccess;
import net.minecraft.world.level.levelgen.FlatLevelSource;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;

/** The blocks of a mini world. */
@Mixin(FlatLevelSource.class)
abstract class FlatLevelSourceMixin {
    @ModifyReturnValue(method = "fillFromNoise", at = @At("RETURN"))
    private CompletableFuture<ChunkAccess> piclient$fill(CompletableFuture<ChunkAccess> made) {
        return made.thenApply(chunk -> MiniWorld.fill((FlatLevelSource) (Object) this, chunk));
    }
}
