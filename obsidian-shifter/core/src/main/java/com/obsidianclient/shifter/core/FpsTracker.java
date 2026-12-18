package com.obsidianclient.shifter.core;

import java.util.Arrays;

/**
 * Zero-allocation frame-time ring buffer computing live FPS and 1% Low FPS.
 */
public final class FpsTracker {
    private static final int CAPACITY = 256;
    private final long[] frameTimesNs = new long[CAPACITY];
    private final long[] scratchSorted = new long[CAPACITY];
    private int head = 0;
    private int count = 0;
    private long lastFrameNs = 0L;

    public void recordFrame() {
        recordFrame(System.nanoTime());
    }

    public void recordFrame(long nowNs) {
        if (lastFrameNs > 0L && nowNs > lastFrameNs) {
            long dt = nowNs - lastFrameNs;
            if (dt < 2_000_000_000L) { // ignore pause/alt-tab spikes > 2s
                frameTimesNs[head] = dt;
                head = (head + 1) & (CAPACITY - 1);
                if (count < CAPACITY) count++;
            }
        }
        lastFrameNs = nowNs;
    }

    public int getAverageFps() {
        if (count == 0) return 0;
        long sum = 0L;
        for (int i = 0; i < count; i++) sum += frameTimesNs[i];
        if (sum <= 0L) return 0;
        return (int) Math.round((count * 1_000_000_000.0) / sum);
    }

    public int getOnePercentLowFps() {
        if (count < 10) return getAverageFps();
        System.arraycopy(frameTimesNs, 0, scratchSorted, 0, count);
        Arrays.sort(scratchSorted, 0, count);
        // 99th percentile frame time = 1% lowest FPS
        int idx = Math.min(count - 1, (int) Math.floor(count * 0.99));
        long p99Ns = scratchSorted[idx];
        if (p99Ns <= 0L) return 0;
        return (int) Math.round(1_000_000_000.0 / p99Ns);
    }

    public void reset() {
        Arrays.fill(frameTimesNs, 0L);
        head = 0;
        count = 0;
        lastFrameNs = 0L;
    }
}
