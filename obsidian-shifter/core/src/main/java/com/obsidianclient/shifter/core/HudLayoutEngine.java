package com.obsidianclient.shifter.core;

import java.util.List;

/**
 * Pure-math HUD layout solver: normalized viewport placement, snap-to-grid,
 * viewport clamping, scale bounds, and magnetic alignment guide lines.
 */
public final class HudLayoutEngine {
    public static final float MIN_SCALE = 0.5f;
    public static final float MAX_SCALE = 2.5f;
    public static final int DEFAULT_GRID_SIZE = 4;
    public static final int SNAP_THRESHOLD_PX = 5;

    private HudLayoutEngine() {}

    public static final class SnapResult {
        public final int x;
        public final int y;
        public final int guideX; // -1 if none
        public final int guideY; // -1 if none

        public SnapResult(int x, int y, int guideX, int guideY) {
            this.x = x;
            this.y = y;
            this.guideX = guideX;
            this.guideY = guideY;
        }
    }

    public static float clampScale(float scale) {
        if (Float.isNaN(scale) || Float.isInfinite(scale)) return 1.0f;
        return Math.max(MIN_SCALE, Math.min(MAX_SCALE, Math.round(scale * 20.0f) / 20.0f));
    }

    public static HudRect resolveRect(
        double normX, double normY,
        int baseWidth, int baseHeight,
        float scale,
        int screenWidth, int screenHeight
    ) {
        float s = clampScale(scale);
        int w = Math.max(8, Math.round(baseWidth * s));
        int h = Math.max(8, Math.round(baseHeight * s));
        int maxX = Math.max(0, screenWidth - w);
        int maxY = Math.max(0, screenHeight - h);
        int px = clampInt((int) Math.round(normX * screenWidth), 0, maxX);
        int py = clampInt((int) Math.round(normY * screenHeight), 0, maxY);
        return new HudRect(px, py, w, h);
    }

    public static SnapResult snapDragPosition(
        int rawX, int rawY, int width, int height,
        int screenWidth, int screenHeight,
        boolean snapToGrid, int gridSize,
        List<HudRect> otherWidgets
    ) {
        int x = rawX;
        int y = rawY;
        int guideX = -1;
        int guideY = -1;

        if (snapToGrid && gridSize > 1) {
            x = Math.round((float) x / gridSize) * gridSize;
            y = Math.round((float) y / gridSize) * gridSize;
        }

        // Center-screen magnetic guides
        int screenCx = screenWidth / 2;
        int screenCy = screenHeight / 2;
        if (Math.abs((x + width / 2) - screenCx) <= SNAP_THRESHOLD_PX) {
            x = screenCx - width / 2;
            guideX = screenCx;
        }
        if (Math.abs((y + height / 2) - screenCy) <= SNAP_THRESHOLD_PX) {
            y = screenCy - height / 2;
            guideY = screenCy;
        }

        // Edge-to-edge magnetic guides with sibling widgets
        if (otherWidgets != null) {
            for (HudRect other : otherWidgets) {
                if (guideX < 0) {
                    if (Math.abs(x - other.x) <= SNAP_THRESHOLD_PX) {
                        x = other.x;
                        guideX = other.x;
                    } else if (Math.abs((x + width) - other.right()) <= SNAP_THRESHOLD_PX) {
                        x = other.right() - width;
                        guideX = other.right();
                    }
                }
                if (guideY < 0) {
                    if (Math.abs(y - other.y) <= SNAP_THRESHOLD_PX) {
                        y = other.y;
                        guideY = other.y;
                    } else if (Math.abs((y + height) - other.bottom()) <= SNAP_THRESHOLD_PX) {
                        y = other.bottom() - height;
                        guideY = other.bottom();
                    }
                }
            }
        }

        x = clampInt(x, 0, Math.max(0, screenWidth - width));
        y = clampInt(y, 0, Math.max(0, screenHeight - height));
        return new SnapResult(x, y, guideX, guideY);
    }

    public static double toNormalized(int px, int screenDim) {
        if (screenDim <= 0) return 0.0;
        double v = (double) px / (double) screenDim;
        return Math.max(0.0, Math.min(1.0, Math.round(v * 10000.0) / 10000.0));
    }

    private static int clampInt(int v, int lo, int hi) {
        return Math.max(lo, Math.min(hi, v));
    }
}
