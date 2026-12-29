package dev.piclient.mixin;

import dev.piclient.Friends;
import dev.piclient.HostedWorld;
import java.util.ArrayList;
import java.util.Collection;
import java.util.List;
import net.minecraft.client.gui.screens.multiplayer.JoinMultiplayerScreen;
import net.minecraft.client.gui.screens.multiplayer.ServerSelectionList;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyArg;

@Mixin(ServerSelectionList.class)
abstract class ServerSelectionListMixin implements HostedWorld.Shelf {
    @Shadow
    @Final
    private JoinMultiplayerScreen screen;

    @Shadow
    @Final
    private List<ServerSelectionList.OnlineServerEntry> onlineServers;

    @Unique
    private List<HostedWorld> piclient$worlds = List.of();

    @Shadow
    private void refreshEntries() {}

    /** Below the saved servers: the game counts rows from the top to move those. */
    @ModifyArg(method = "refreshEntries", at = @At(value = "INVOKE",
            target = "Lnet/minecraft/client/gui/screens/multiplayer/ServerSelectionList;replaceEntries(Ljava/util/Collection;)V"))
    private Collection<ServerSelectionList.Entry> piclient$addWorlds(Collection<ServerSelectionList.Entry> rows) {
        List<ServerSelectionList.Entry> all = new ArrayList<>(rows);
        all.addAll(Math.min(onlineServers.size(), all.size()), piclient$worlds);
        return all;
    }

    @Override
    public void piclient$update() {
        List<Friends.World> worlds = Friends.joinable();
        if (worlds.stream().map(w -> w.host).toList().equals(piclient$worlds.stream().map(HostedWorld::host).toList())) {
            return;
        }
        List<HostedWorld> before = piclient$worlds;
        piclient$worlds = worlds.stream().map(w -> before.stream().filter(b -> b.host().equals(w.host)).findFirst()
                .orElseGet(() -> new HostedWorld(screen, w))).toList();
        refreshEntries();
    }
}
