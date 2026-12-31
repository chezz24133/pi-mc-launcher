package dev.piclient.mixin;

import com.llamalad7.mixinextras.injector.wrapoperation.Operation;
import com.llamalad7.mixinextras.injector.wrapoperation.WrapOperation;
import dev.piclient.Backstage;
import java.util.function.Function;
import net.minecraft.client.Minecraft;
import net.minecraft.client.gui.Gui;
import net.minecraft.client.gui.screens.Screen;
import net.minecraft.server.MinecraftServer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/** Opening a world in two parts for {@link Backstage}: starting it behind the title screen, and joining it later. */
@Mixin(Minecraft.class)
abstract class MinecraftWorldMixin {
    @Inject(method = "doWorldLoad", at = @At("HEAD"))
    private void piclient$another(CallbackInfo ci) {
        Backstage.leave((Minecraft) (Object) this, true);
    }

    @WrapOperation(method = "doWorldLoad", at = @At(value = "INVOKE", target = "Lnet/minecraft/client/Minecraft;disconnectWithProgressScreen()V"))
    private void piclient$stay(Minecraft mc, Operation<Void> original) {
        if (Backstage.part() == Backstage.Part.ALL) {
            original.call(mc);
        }
    }

    @WrapOperation(method = "doWorldLoad", at = @At(value = "INVOKE", target = "Lnet/minecraft/client/gui/Gui;setScreen(Lnet/minecraft/client/gui/screens/Screen;)V"))
    private void piclient$noScreen(Gui gui, Screen screen, Operation<Void> original) {
        if (Backstage.part() != Backstage.Part.LOAD) {
            original.call(gui, screen);
        }
    }

    @WrapOperation(method = "doWorldLoad", at = @At(value = "INVOKE", target = "Lnet/minecraft/client/Minecraft;setScreen(Lnet/minecraft/client/gui/screens/Screen;)V"))
    private void piclient$noScreenBefore26(Minecraft mc, Screen screen, Operation<Void> original) {
        if (Backstage.part() != Backstage.Part.LOAD) {
            original.call(mc, screen);
        }
    }

    @WrapOperation(method = "doWorldLoad", at = @At(value = "INVOKE", target = "Lnet/minecraft/server/MinecraftServer;spin(Ljava/util/function/Function;)Lnet/minecraft/server/MinecraftServer;"))
    private MinecraftServer piclient$same(Function<Thread, MinecraftServer> maker, Operation<MinecraftServer> original) {
        return Backstage.part() == Backstage.Part.JOIN ? Backstage.server() : original.call(maker);
    }

    @Inject(method = "doWorldLoad", cancellable = true,
            at = @At(value = "INVOKE", target = "Lnet/minecraft/util/profiling/Profiler;get()Lnet/minecraft/util/profiling/ProfilerFiller;", ordinal = 0))
    private void piclient$enough(CallbackInfo ci) {
        if (Backstage.part() == Backstage.Part.LOAD) {
            ci.cancel();
        }
    }

    @Inject(method = "stop", at = @At("HEAD"))
    private void piclient$over(CallbackInfo ci) {
        if (((Minecraft) (Object) this).isSameThread()) {
            Backstage.leave((Minecraft) (Object) this, true);
        }
    }
}
