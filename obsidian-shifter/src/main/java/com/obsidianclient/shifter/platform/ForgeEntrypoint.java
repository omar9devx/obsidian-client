package com.obsidianclient.shifter.platform;

import com.obsidianclient.shifter.ShifterClient;
import com.obsidianclient.shifter.core.ShifterModule;
import com.obsidianclient.shifter.render.HudOverlayRenderer;
import com.obsidianclient.shifter.render.ShifterMenuScreen;
import net.minecraft.client.KeyMapping;
import net.minecraft.client.Minecraft;
import net.minecraftforge.client.event.RegisterKeyMappingsEvent;
import net.minecraftforge.client.event.RenderGuiOverlayEvent;
import net.minecraftforge.common.MinecraftForge;
import net.minecraftforge.event.TickEvent;
import net.minecraftforge.fml.common.Mod;
import net.minecraftforge.fml.javafmlmod.FMLJavaModLoadingContext;
import net.minecraftforge.fml.loading.FMLPaths;
import org.lwjgl.glfw.GLFW;

/**
 * Forge client entrypoint for ObsidianShifter (Wave 1: 1.20.1).
 */
@Mod(ShifterClient.MOD_ID)
public final class ForgeEntrypoint {
    private final KeyMapping openMenuKey = new KeyMapping("key.obsidian_shifter.menu", GLFW.GLFW_KEY_RIGHT_SHIFT, "category.obsidian_shifter");
    private final KeyMapping zoomKey = new KeyMapping("key.obsidian_shifter.zoom", GLFW.GLFW_KEY_C, "category.obsidian_shifter");
    private final KeyMapping toggleSprintKey = new KeyMapping("key.obsidian_shifter.togglesprint", GLFW.GLFW_KEY_I, "category.obsidian_shifter");
    private final KeyMapping toggleSneakKey = new KeyMapping("key.obsidian_shifter.togglesneak", GLFW.GLFW_KEY_K, "category.obsidian_shifter");
    private final KeyMapping freelookKey = new KeyMapping("key.obsidian_shifter.freelook", GLFW.GLFW_KEY_LEFT_ALT, "category.obsidian_shifter");
    private Double savedGamma = null;

    public ForgeEntrypoint() {
        ShifterClient.init(FMLPaths.CONFIGDIR.get());
        FMLJavaModLoadingContext.get().getModEventBus().addListener(this::onRegisterKeys);
        MinecraftForge.EVENT_BUS.addListener(this::onClientTick);
        MinecraftForge.EVENT_BUS.addListener(this::onRenderOverlay);
    }

    private void onRegisterKeys(RegisterKeyMappingsEvent event) {
        event.register(openMenuKey);
        event.register(zoomKey);
        event.register(toggleSprintKey);
        event.register(toggleSneakKey);
        event.register(freelookKey);
    }

    private void onClientTick(TickEvent.ClientTickEvent event) {
        if (event.phase != TickEvent.Phase.END) return;
        Minecraft mc = Minecraft.getInstance();
        ShifterClient client = ShifterClient.get();
        while (openMenuKey.consumeClick()) {
            if (mc.screen == null) mc.setScreen(new ShifterMenuScreen());
        }
        while (toggleSprintKey.consumeClick()) {
            if (client.isModuleEnabled("togglesprint")) client.toggleSprint();
        }
        ShifterModule tsMod = client.config().registry.get("togglesprint");
        boolean allowSneak = client.isModuleEnabled("togglesprint") && tsMod != null && tsMod.getBool("toggle_sneak", false);
        while (toggleSneakKey.consumeClick()) {
            if (allowSneak) client.toggleSneak();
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
            if (savedGamma == null) savedGamma = mc.options.gamma().get();
            if (Math.abs(mc.options.gamma().get() - target) > 0.05) {
                mc.options.gamma().set(target);
            }
        } else if (savedGamma != null) {
            mc.options.gamma().set(savedGamma);
            savedGamma = null;
        }
    }

    private void onRenderOverlay(RenderGuiOverlayEvent.Post event) {
        HudOverlayRenderer.render(event.getGuiGraphics(), Minecraft.getInstance());
    }
}
