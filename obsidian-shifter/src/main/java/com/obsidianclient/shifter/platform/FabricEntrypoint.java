package com.obsidianclient.shifter.platform;

import com.obsidianclient.shifter.ShifterClient;
import com.obsidianclient.shifter.core.ShifterModule;
import com.obsidianclient.shifter.render.HudOverlayRenderer;
import com.obsidianclient.shifter.render.ShifterMenuScreen;
import net.fabricmc.api.ClientModInitializer;
import net.fabricmc.fabric.api.client.event.lifecycle.v1.ClientTickEvents;
import net.fabricmc.fabric.api.client.keybinding.v1.KeyBindingHelper;
import net.fabricmc.fabric.api.client.rendering.v1.HudRenderCallback;
import net.fabricmc.loader.api.FabricLoader;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import org.lwjgl.glfw.GLFW;

/**
 * Fabric client entrypoint for ObsidianShifter (Wave 1: 1.20.1 -> 26.4).
 */
public final class FabricEntrypoint implements ClientModInitializer {
    private KeyMapping openMenuKey;
    private KeyMapping zoomKey;
    private KeyMapping toggleSprintKey;
    private KeyMapping toggleSneakKey;
    private KeyMapping freelookKey;
    private Double savedGamma = null;

    @Override
    public void onInitializeClient() {
        ShifterClient.init(FabricLoader.getInstance().getConfigDir());

        openMenuKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
            "key.obsidian_shifter.menu", GLFW.GLFW_KEY_RIGHT_SHIFT, "category.obsidian_shifter"
        ));
        zoomKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
            "key.obsidian_shifter.zoom", GLFW.GLFW_KEY_C, "category.obsidian_shifter"
        ));
        toggleSprintKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
            "key.obsidian_shifter.togglesprint", GLFW.GLFW_KEY_I, "category.obsidian_shifter"
        ));
        toggleSneakKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
            "key.obsidian_shifter.togglesneak", GLFW.GLFW_KEY_K, "category.obsidian_shifter"
        ));
        freelookKey = KeyBindingHelper.registerKeyBinding(new KeyMapping(
            "key.obsidian_shifter.freelook", GLFW.GLFW_KEY_LEFT_ALT, "category.obsidian_shifter"
        ));

        ClientTickEvents.END_CLIENT_TICK.register(this::onClientTick);
        HudRenderCallback.EVENT.register((drawContext, tickDelta) ->
            HudOverlayRenderer.render(drawContext, Minecraft.getInstance())
        );
    }

    private void onClientTick(Minecraft mc) {
        ShifterClient client = ShifterClient.get();
        while (openMenuKey.consumeClick()) {
            if (mc.screen == null) {
                mc.setScreen(new ShifterMenuScreen());
            }
        }
        while (toggleSprintKey.consumeClick()) {
            if (client.isModuleEnabled("togglesprint")) {
                client.toggleSprint();
            }
        }
        ShifterModule tsMod = client.config().registry.get("togglesprint");
        boolean allowSneak = client.isModuleEnabled("togglesprint") && tsMod != null && tsMod.getBool("toggle_sneak", false);
        while (toggleSneakKey.consumeClick()) {
            if (allowSneak) {
                client.toggleSneak();
            }
        }
        ShifterModule flMod = client.config().registry.get("freelook");
        if (client.isModuleEnabled("freelook")) {
            boolean holdMode = flMod == null || flMod.getBool("hold_mode", true);
            if (holdMode) {
                client.setFreelookActive(freelookKey.isDown());
            } else {
                while (freelookKey.consumeClick()) {
                    client.setFreelookActive(!client.isFreelookActive());
                }
            }
        } else {
            client.setFreelookActive(false);
        }

        client.zoom().setZooming(client.isModuleEnabled("zoom") && zoomKey.isDown());
        if (mc.player != null) {
            if (client.isModuleEnabled("togglesprint") && client.isSprintToggled()) {
                mc.options.keySprint.setDown(true);
            }
            if (allowSneak && client.isSneakToggled()) {
                mc.options.keyShift.setDown(true);
            }
            if (mc.player.hurtTime > 0) {
                client.combat().recordDamageTaken();
            }
        }
        if (client.isModuleEnabled("fullbright")) {
            ShifterModule fb = client.config().registry.get("fullbright");
            double target = fb != null ? fb.getNumber("gamma", 15.0) : 15.0;
            if (savedGamma == null) {
                savedGamma = mc.options.gamma().get();
            }
            if (Math.abs(mc.options.gamma().get() - target) > 0.05) {
                mc.options.gamma().set(target);
            }
        } else if (savedGamma != null) {
            mc.options.gamma().set(savedGamma);
            savedGamma = null;
        }
    }
}
