package dev.piclient;

import net.minecraft.client.gui.components.AbstractWidget;

import java.lang.reflect.Field;
import java.util.List;

/**
 * Essential's left side of the title screen: its own player, the wardrobe below that, and a red label about its sales.
 * There is no stand-in for the label. Nothing of Essential can be found by a mixin, as it is loaded too late for that.
 */
final class EssentialBar {
    private static boolean broken;

    private EssentialBar() {}

    /** player: the stand-in for Essential's player. True if the bar was there and now isn't. */
    static boolean remove(AbstractWidget player) {
        if (broken) {
            return false;
        }
        try {
            Object part = player.getClass().getMethod("getEssentialComponent").invoke(player);
            if (part == null) {
                part = container(player);
            }
            for (int i = 0; part != null && i < 12; i++) {
                Object parent = part.getClass().getMethod("getParent").invoke(part);
                if (parent == null || parent == part) {
                    return false;
                }
                if (part.getClass().getSimpleName().equals("LeftSideBar")) {
                    if (!((List<?>) parent.getClass().getMethod("getChildren").invoke(parent)).contains(part)) {
                        return false;
                    }
                    Class<?> any = parent.getClass().getClassLoader().loadClass("gg.essential.elementa.UIComponent");
                    any.getMethod("removeChild", any).invoke(parent, part);
                    return true;
                }
                part = parent;
            }
        } catch (ReflectiveOperationException | RuntimeException e) {
            broken = true; // another version of Essential: its label stays
            Lobby.LOG.info("Essential's side bar can't be hidden: {}", e.toString());
        }
        return false;
    }

    private static Object container(AbstractWidget player) throws ReflectiveOperationException {
        Field field = player.getClass().getSuperclass().getDeclaredField("essentialContainer");
        field.setAccessible(true);
        return field.get(player);
    }
}
