package com.obsidianclient.shifter.mixin;

import com.obsidianclient.shifter.ShifterClient;
import com.obsidianclient.shifter.core.ShifterModule;
import net.minecraft.client.multiplayer.ClientLevel;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Client-side Time & Weather override for the TimeChanger module.
 */
@Mixin(ClientLevel.class)
public final class ClientLevelTimeMixin {
    @Inject(method = "getDayTime", at = @At("RETURN"), cancellable = true)
    private void obsidianShifter$overrideDayTime(CallbackInfoReturnable<Long> cir) {
        ShifterClient client = ShifterClient.get();
        if (!client.isModuleEnabled("timechanger")) return;
        ShifterModule mod = client.config().registry.get("timechanger");
        String preset = mod != null ? mod.getString("time_preset", "sunset") : "sunset";
        long mapped = switch (preset.toLowerCase()) {
            case "day" -> 1000L;
            case "noon" -> 6000L;
            case "midnight" -> 18000L;
            default -> 12500L; // sunset
        };
        cir.setReturnValue(mapped);
    }

    @Inject(method = "getRainLevel", at = @At("RETURN"), cancellable = true)
    private void obsidianShifter$clearRain(float delta, CallbackInfoReturnable<Float> cir) {
        ShifterClient client = ShifterClient.get();
        if (!client.isModuleEnabled("timechanger")) return;
        ShifterModule mod = client.config().registry.get("timechanger");
        if (mod != null && mod.getBool("clear_weather", true)) {
            cir.setReturnValue(0.0f);
        }
    }
}
