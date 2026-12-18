package com.obsidianclient.shifter.mixin;

import com.obsidianclient.shifter.ShifterClient;
import net.minecraft.client.renderer.GameRenderer;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Applies smooth exponential camera zoom multiplier to rendered FOV.
 */
@Mixin(GameRenderer.class)
public final class GameRendererFovMixin {
    @Inject(method = "getFov", at = @At("RETURN"), cancellable = true)
    private void obsidianShifter$applySmoothZoom(CallbackInfoReturnable<Double> cir) {
        ShifterClient client = ShifterClient.get();
        if (!client.isModuleEnabled("zoom")) return;
        double base = cir.getReturnValue();
        double zoomed = client.zoom().applyToFov(base, 0.016f);
        if (Math.abs(zoomed - base) > 0.01) {
            cir.setReturnValue(zoomed);
        }
    }
}
