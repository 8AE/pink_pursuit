/* macOS Metal presenter. The OpenGL backend still rasterizes PlayStation
 * VRAM; this path owns window presentation, motion interpolation and the
 * CAMetalLayer swap. C linkage so the patched GL renderer can call it. */
#ifndef PINK_METAL_H
#define PINK_METAL_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

struct SDL_Window;

int pink_metal_init(struct SDL_Window *window);
void pink_metal_shutdown(void);
int pink_metal_ready(void);
const char *pink_metal_device_name(void);

/* Capture the current OpenGL window framebuffer as the newest native frame. */
int pink_metal_capture(int width, int height);

/* Ensure interpolation resources for a native frame of this size. */
int pink_metal_prepare(int width, int height);

void pink_metal_estimate(void);
void pink_metal_draw_phase(float phase);
void pink_metal_present_native(void);
void pink_metal_store_previous(void);
void pink_metal_hold_interpolated(void);

/* Read the GL back buffer and present it through Metal. Returns 1 when the
 * Metal path handled the frame so the caller can skip a second present. */
int pink_metal_swap(struct SDL_Window *window);

/* Offscreen check: a GL-order image (row 0 = bottom) must present right-side-up. */
int pink_metal_orientation_self_test(void);

#ifdef __cplusplus
}
#endif

#endif
