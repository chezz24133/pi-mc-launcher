package dev.piclient.mixin;

import dev.piclient.Enter;
import dev.piclient.Backstage;
import java.util.concurrent.CompletableFuture;
import net.minecraft.server.MinecraftServer;
import net.minecraft.server.level.ServerLevel;
import net.minecraft.server.network.config.PrepareSpawnTask;
import net.minecraft.server.players.NameAndId;
import net.minecraft.world.phys.Vec2;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.ModifyArg;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Whoever comes from the title screen appears where they stood there. */
@Mixin(PrepareSpawnTask.class)
abstract class PrepareSpawnTaskMixin {
    @Unique
    private static final String PREPARING = "Lnet/minecraft/server/network/config/PrepareSpawnTask$Preparing;<init>(Lnet/minecraft/server/network/config/PrepareSpawnTask;"
            + "Lnet/minecraft/server/level/ServerLevel;Ljava/util/concurrent/CompletableFuture;Lnet/minecraft/world/phys/Vec2;)V";

    @Shadow
    @Final
    private MinecraftServer server;
    @Shadow
    @Final
    private NameAndId nameAndId;
    @Unique
    private Backstage.Landing piclient$landing;
    @Unique
    private ServerLevel piclient$from;

    @Inject(method = "start", at = @At("HEAD"))
    private void piclient$find(CallbackInfo ci) {
        piclient$landing = Backstage.landing(server, nameAndId.id());
    }

    @ModifyArg(method = "start", index = 1, at = @At(value = "INVOKE", target = PREPARING))
    private ServerLevel piclient$level(ServerLevel level) {
        piclient$from = level;
        return piclient$landing == null ? level : piclient$landing.level();
    }

    @ModifyArg(method = "start", index = 2, at = @At(value = "INVOKE", target = PREPARING))
    private CompletableFuture<Vec3> piclient$position(CompletableFuture<Vec3> position) {
        if (piclient$landing == null) {
            return position;
        }
        Vec3 left = position.getNow(null);
        if (left != null && server.isSingleplayerOwner(nameAndId) && (piclient$from != piclient$landing.level() || left.distanceTo(piclient$landing.at()) > 12)) {
            Enter.left(piclient$from.dimension().identifier().toString(), left);
        }
        return CompletableFuture.completedFuture(piclient$landing.at());
    }

    @ModifyArg(method = "start", index = 3, at = @At(value = "INVOKE", target = PREPARING))
    private Vec2 piclient$angle(Vec2 angle) {
        return piclient$landing == null ? angle : new Vec2(piclient$landing.yaw(), 0);
    }
}
