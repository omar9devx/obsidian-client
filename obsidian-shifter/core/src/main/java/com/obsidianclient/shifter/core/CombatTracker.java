package com.obsidianclient.shifter.core;

/**
 * Zero-allocation PvP combat metrics tracker (Reach distance in blocks + Combo hit streak).
 */
public final class CombatTracker {
    private double lastReachBlocks = 0.0;
    private long lastReachMs = 0L;
    private int comboCount = 0;
    private int lastTargetEntityId = -1;
    private long lastHitMs = 0L;

    public void recordAttackHit(int targetEntityId, double distanceBlocks, long nowMs) {
        if (distanceBlocks > 0.0 && distanceBlocks <= 8.0) {
            this.lastReachBlocks = distanceBlocks;
            this.lastReachMs = nowMs;
        }
        if (targetEntityId == lastTargetEntityId && (nowMs - lastHitMs) <= 3500L) {
            comboCount++;
        } else {
            lastTargetEntityId = targetEntityId;
            comboCount = 1;
        }
        lastHitMs = nowMs;
    }

    public void recordDamageTaken() {
        comboCount = 0;
    }

    public double getActiveReach(long nowMs, double decaySeconds) {
        long decayMs = Math.max(500L, Math.round(decaySeconds * 1000.0));
        if (lastReachMs == 0L || (nowMs - lastReachMs) > decayMs) {
            return 0.0;
        }
        return lastReachBlocks;
    }

    public int getActiveCombo(long nowMs, double timeoutSeconds) {
        long timeoutMs = Math.max(1000L, Math.round(timeoutSeconds * 1000.0));
        if (lastHitMs == 0L || (nowMs - lastHitMs) > timeoutMs) {
            comboCount = 0;
            return 0;
        }
        return comboCount;
    }

    public void reset() {
        lastReachBlocks = 0.0;
        lastReachMs = 0L;
        comboCount = 0;
        lastTargetEntityId = -1;
        lastHitMs = 0L;
    }
}
