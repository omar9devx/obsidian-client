package com.obsidianclient.shifter.mixin;

import com.obsidianclient.shifter.ShifterClient;
import net.minecraft.client.gui.Gui;
import net.minecraft.client.gui.GuiGraphics;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Suppresses vanilla crosshair when ObsidianShifter Custom Crosshair is enabled.
 */
@Mixin(Gui.class)
public final class GuiCrosshairMixin {
    @Inject(method = "renderCrosshair", at = @At("HEAD"), cancellable = true)
    private void obsidianShifter$suppressVanillaCrosshair(GuiGraphics guiGraphics, CallbackInfo ci) {
        if (ShifterClient.get().isModuleEnabled("crosshair")) {
            ci.cancel();
        }
    }
}
