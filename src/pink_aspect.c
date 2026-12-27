#include "pink_aspect.h"

#include <string.h>

void pink_widen_dialogue(int32_t x[4], int32_t y[4], int width, int margin) {
    /* The US version animates two black quads in 512-column coordinates.
     * The lower one slides up from beyond the visible 228 lines, keeping
     * its full 239-line height. Leave every other HUD primitive alone. */
    if (margin <= 0 || width != 512 || x[0] != 1 || x[1] != width ||
        x[2] != x[0] || x[3] != x[1] || y[0] != y[1] || y[2] != y[3]) return;
    int top = y[0] == 1 && y[2] >= 4 && y[2] <= 40 && y[2] % 4 == 0;
    int bottom = y[0] >= 196 && y[0] <= 236 && y[0] % 4 == 0 && y[2] - y[0] == 239;
    if (!top && !bottom) return;
    if (top) y[0] = y[1] = 0;
    x[0] = x[2] = -margin;
    x[1] = x[3] = width + margin;
}

int pink_aspect_parse(const char *text, int *mode) {
    if (!text || !mode) return -1;
    if (!strcmp(text, "4:3") || !strcmp(text, "classic") || !strcmp(text, "4/3")) {
        *mode = PINK_ASPECT_CLASSIC;
        return 0;
    }
    if (!strcmp(text, "16:9") || !strcmp(text, "widescreen") || !strcmp(text, "16/9")) {
        *mode = PINK_ASPECT_WIDE;
        return 0;
    }
    if (!strcmp(text, "auto") || !strcmp(text, "window")) {
        *mode = PINK_ASPECT_AUTO;
        return 0;
    }
    return -1;
}

void pink_aspect_ratio(int mode, int *num, int *den) {
    if (mode == PINK_ASPECT_WIDE || mode == PINK_ASPECT_AUTO) {
        if (num) *num = 16;
        if (den) *den = 9;
        return;
    }
    if (num) *num = 4;
    if (den) *den = 3;
}

void pink_aspect_window(int mode, int width, int *out_w, int *out_h) {
    int num = 4, den = 3;
    if (width < 1) width = 1280;
    pink_aspect_ratio(mode, &num, &den);
    if (out_w) *out_w = width;
    if (out_h) *out_h = (width * den) / num;
}

void pink_aspect_fit(int src_w, int src_h, int dst_w, int dst_h,
                     int *x, int *y, int *w, int *h) {
    int dw, dh;
    if (src_w < 1) src_w = 1;
    if (src_h < 1) src_h = 1;
    if (dst_w < 1) dst_w = 1;
    if (dst_h < 1) dst_h = 1;
    dw = dst_w;
    dh = (int)(((long long)dst_w * src_h) / src_w);
    if (dh > dst_h) {
        dh = dst_h;
        dw = (int)(((long long)dst_h * src_w) / src_h);
    }
    if (x) *x = (dst_w - dw) / 2;
    if (y) *y = (dst_h - dh) / 2;
    if (w) *w = dw;
    if (h) *h = dh;
}

int pink_aspect_wide_margin(int display_w, int num, int den) {
    int wide_w;
    if (display_w < 1 || num < 1 || den < 1) return 0;
    if ((long long)num * 3 <= (long long)den * 4) return 0;
    /* 4:3 display pixels are not square: a 320x240 frame is shown as 4:3, so
     * 16:9 needs 320 * (16/9) / (4/3) = 426.67 -> 426 columns. */
    wide_w = (int)(((long long)display_w * num * 3) / ((long long)den * 4));
    if (wide_w <= display_w) return 0;
    return (wide_w - display_w) / 2;
}
