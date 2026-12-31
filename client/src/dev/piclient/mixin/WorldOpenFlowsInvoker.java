package dev.piclient.mixin;

import net.minecraft.client.gui.screens.worldselection.WorldOpenFlows;
import net.minecraft.server.WorldLoader;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Invoker;

@Mixin(WorldOpenFlows.class)
public interface WorldOpenFlowsInvoker {
    @Invoker("loadWorldDataBlocking")
    <D, R> R piclient$load(WorldLoader.PackConfig packs, WorldLoader.WorldDataSupplier<D> data, WorldLoader.ResultFactory<D, R> result) throws Exception;
}
