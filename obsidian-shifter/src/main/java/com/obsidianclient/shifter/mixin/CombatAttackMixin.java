package com.obsidianclient.shifter.mixin;

import com.obsidianclient.shifter.ShifterClient;
import net.minecraft.client.Minecraft;
import net.minecraft.client.multiplayer.MultiPlayerGameMode;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.entity.player.Player;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * Records live PvP attack hit distance (Reach) and consecutive hit streaks (Combo).
 */
@Mixin(MultiPlayerGameMode.class)
public final class CombatAttackMixin {
    @Inject(method = "attack", at = @At("HEAD"))
    private void obsidianShifter$onAttack(Player player, Entity target, CallbackInfo ci) {
        if (player == null || target == null) return;
        Minecraft mc = Minecraft.getInstance();
        if (mc.player == null || player != mc.player) return;
        ShifterClient client = ShifterClient.get();
        if (!client.isModuleEnabled("reach") && !client.isModuleEnabled("combo")) return;
        double dist = player.getEyePosition().distanceTo(target.getBoundingBox().getCenter());
        client.combat().recordAttackHit(target.getId(), dist, System.currentTimeMillis());
    }
}
