package com.obsidianclient.shifter.core;

/**
 * Zero-allocation circular ring buffer tracking LMB/RMB clicks per second
 * over a sliding 1000ms monotonic window.
 */
public final class CpsTracker {
    private static final int CAPACITY = 128;
    private static final long WINDOW_NS = 1_000_000_000L;

    private final long[] leftRing = new long[CAPACITY];
    private final long[] rightRing = new long[CAPACITY];
    private int leftHead = 0;
    private int rightHead = 0;

    public void recordLeftClick() {
        recordLeftClick(System.nanoTime());
    }

    public void recordLeftClick(long nowNs) {
        leftRing[leftHead] = nowNs;
        leftHead = (leftHead + 1) & (CAPACITY - 1);
    }

    public void recordRightClick() {
        recordRightClick(System.nanoTime());
    }

    public void recordRightClick(long nowNs) {
        rightRing[rightHead] = nowNs;
        rightHead = (rightHead + 1) & (CAPACITY - 1);
    }

    public int getLeftCps() {
        return countWithin(leftRing, System.nanoTime());
    }

    public int getLeftCps(long nowNs) {
        return countWithin(leftRing, nowNs);
    }

    public int getRightCps() {
        return countWithin(rightRing, System.nanoTime());
    }

    public int getRightCps(long nowNs) {
        return countWithin(rightRing, nowNs);
    }

    public void reset() {
        for (int i = 0; i < CAPACITY; i++) {
            leftRing[i] = 0L;
            rightRing[i] = 0L;
        }
        leftHead = 0;
        rightHead = 0;
    }

    private static int countWithin(long[] ring, long nowNs) {
        long cutoff = nowNs - WINDOW_NS;
        int count = 0;
        for (int i = 0; i < CAPACITY; i++) {
            long ts = ring[i];
            if (ts > 0L && ts >= cutoff && ts <= nowNs) {
                count++;
            }
        }
        return count;
    }
}
