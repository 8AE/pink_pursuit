/* Display aspect helpers shared by the presenters, launcher hook and tests.
 * Square-pixel destination fit: keep the source picture's proportions and
 * letterbox or pillarbox the rest of the window. */
#ifndef PINK_ASPECT_H
#define PINK_ASPECT_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum PinkAspectMode {
    PINK_ASPECT_CLASSIC = 0, /* 4:3 */
    PINK_ASPECT_WIDE = 1,    /* 16:9 */
    PINK_ASPECT_AUTO = 2     /* follow the window, capped at 16:9 */
};

/* Parse "4:3", "16:9", "auto" (also "widescreen" / "classic"). Returns 0 on
 * success. Unknown or empty text leaves *mode unchanged and returns -1. */
int pink_aspect_parse(const char *text, int *mode);

void pink_aspect_ratio(int mode, int *num, int *den);

/* Default client size for a 1280-wide window: 1280x960 at 4:3, 1280x720 at
 * 16:9. Auto uses the 16:9 opening size. */
void pink_aspect_window(int mode, int width, int *out_w, int *out_h);

/* Largest src_w:src_h rectangle centered in dst_w x dst_h. */
void pink_aspect_fit(int src_w, int src_h, int dst_w, int dst_h,
                     int *x, int *y, int *w, int *h);

/* Native-wide 16:9 reveal on a 320-wide PlayStation display: 53 columns per
 * side, 426 total. 4:3 returns a zero margin. */
int pink_aspect_wide_margin(int display_w, int num, int den);

/* Only called for opaque black GP0 quads in a native-wide view. */
void pink_widen_dialogue(int32_t x[4], int32_t y[4], int width, int margin);

#ifdef __cplusplus
}
#endif

#endif
