package dev.piclient.mixin;

import net.minecraft.client.gui.components.AbstractWidget;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.gen.Accessor;

/** 26.4 doesn't let everyone hide a button any more. */
@Mixin(AbstractWidget.class)
public interface WidgetAccessor {
    @Accessor("visible")
    void piclient$visible(boolean visible);
}
