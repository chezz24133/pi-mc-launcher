package dev.piclient.mixin;

import net.minecraft.client.server.IntegratedServer;
import net.minecraft.client.server.LanServerPinger;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(IntegratedServer.class)
public interface PublishedAccessor {
    @Accessor("publishedPort")
    void piclient$port(int port);

    @Accessor("lanPinger")
    LanServerPinger piclient$pinger();

    @Accessor("lanPinger")
    void piclient$pinger(LanServerPinger pinger);
}
