package dev.piclient.mixin;

import net.minecraft.client.Minecraft;
import net.minecraft.client.server.IntegratedServer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

@Mixin(Minecraft.class)
public interface MinecraftAccessor {
    @Accessor("singleplayerServer")
    void piclient$server(IntegratedServer server);

    @Accessor("isLocalServer")
    void piclient$local(boolean local);
}
