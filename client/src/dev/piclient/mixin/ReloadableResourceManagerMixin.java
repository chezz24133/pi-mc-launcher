package dev.piclient.mixin;

import dev.piclient.Bloom;
import java.util.List;
import net.minecraft.server.packs.PackResources;
import net.minecraft.server.packs.resources.ReloadableResourceManager;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

@Mixin(ReloadableResourceManager.class)
abstract class ReloadableResourceManagerMixin {
    @ModifyVariable(method = "createReload", at = @At("HEAD"), argsOnly = true)
    private List<PackResources> piclient$addShaders(List<PackResources> packs) {
        return Bloom.withShaders(packs);
    }
}
