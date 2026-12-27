/* Private to the present thread's GL context. It owns the retained color
 * image, never guest memory or a slot after the engine releases it. */
static void gl_window_swap(void);
#include "pink_aspect.h"
#ifdef PINK_HAS_METAL
#include "pink_metal.h"
#endif
static struct {
    int fps, width, height, failed, stats;
    uint64_t frequency, started, last, next, native, extra, skipped;
    GLuint previous, flow, fbo, vao, estimate, sample;
    GLint phase;
} pink;

/* Search in 240-line coordinates, regardless of the internal rendering scale.
 * Favor horizontal motion in this side scroller. The low-resolution velocity
 * field is shared by all extra samples of a pair. Keep unmoving pixels exact,
 * and select a real frame on poor matches (reveals, HUD changes and cuts). */
#define PINK_GLSL(...) "#version 330 core\n" #__VA_ARGS__
static const char *pink_vertex = PINK_GLSL(
    out vec2 uv;
    void main() {
        uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
        gl_Position = vec4(uv * 2.0 - 1.0, 0.0, 1.0);
    }
);
static const char *pink_motion = PINK_GLSL(
    in vec2 uv;
    out vec4 field;
    uniform sampler2D older, newer;
    uniform vec2 pixel;

    float cost(vec2 delta) {
        vec2 offset = delta * pixel * 0.5;
        float error = 0.0;
        for (int y = -1; y <= 1; ++y)
            for (int x = -1; x <= 1; ++x) {
                vec2 p = uv + vec2(x, y) * pixel * 1.75;
                vec3 diff = textureLod(older, p - offset, 0.0).rgb
                          - textureLod(newer, p + offset, 0.0).rgb;
                error += dot(abs(diff), vec3(0.30, 0.55, 0.15));
            }
        return error / 9.0 + dot(delta, delta) * 0.00012;
    }
    void main() {
        vec2 best = vec2(0.0);
        float score = cost(best);
        if (score > 0.009) {
            for (int x = -10; x <= 10; ++x) {
                vec2 d = vec2(x, 0);
                float s = cost(d);
                if (s < score) { score = s; best = d; }
            }
            for (int y = -6; y <= 6; ++y) {
                vec2 d = vec2(best.x, y);
                float s = cost(d);
                if (s < score) { score = s; best = d; }
            }
        }
        field = vec4(best * pixel, 1.0 - smoothstep(0.04, 0.13, score), 1.0);
    }
);
static const char *pink_sample = PINK_GLSL(
    in vec2 uv;
    out vec4 color;
    uniform sampler2D older, newer, flow;
    uniform float phase;
    void main() {
        vec3 a = texture(older, uv).rgb;
        vec3 b = texture(newer, uv).rgb;
        vec3 motion = texture(flow, uv).xyz;
        vec3 left = texture(older, uv - motion.xy * phase).rgb;
        vec3 right = texture(newer, uv + motion.xy * (1.0 - phase)).rgb;
        float similarity = 1.0 - smoothstep(0.14, 0.42, length(left - right));
        float moving = smoothstep(0.01, 0.06, length(a - b));
        vec3 nearest = phase < 0.5 ? a : b;
        color = vec4(mix(nearest, mix(left, right, phase),
                         motion.z * moving * similarity), 1.0);
    }
);
#undef PINK_GLSL

/* Called on the window owner before pt_start(). Zero disables generation,
 * -1 requests throughput limited only by the GPU and the native deadline. */
static void pink_configure(void) {
    memset(&pink, 0, sizeof pink);
    pink.frequency = SDL_GetPerformanceFrequency();
    pink.stats = getenv("PINK_PRESENT_STATS") != NULL;
    const char *rate = getenv("PINK_FPS");
    if (!pink.frequency || psx_capture_requested()) return;
    if (!rate || !strcmp(rate, "display")) {
        SDL_DisplayMode mode;
        int display = SDL_GetWindowDisplayIndex(s_win);
        if (display >= 0 && SDL_GetCurrentDisplayMode(display, &mode) == 0)
            pink.fps = (int)(mode.refresh_rate + 0.5);
    } else if (!strcmp(rate, "unlocked")) {
        pink.fps = -1;
    } else {
        pink.fps = atoi(rate);
    }
    if (pink.fps != -1 && (pink.fps <= 60 || pink.fps > 500)) pink.fps = 0;
}

static void pink_release_images(void) {
    glDeleteTextures(1, &pink.previous);
    glDeleteTextures(1, &pink.flow);
    p_glDeleteFramebuffers(1, &pink.fbo);
    pink.previous = pink.flow = pink.fbo = 0;
    pink.last = 0;
}

static void pink_stats(void) {
    const char *log = getenv("PINK_PRESENT_STATS");
    if (log && *log && pink.started) {
        double elapsed = (double)(SDL_GetPerformanceCounter() - pink.started) / pink.frequency;
        FILE *out = fopen(log, "w");
        if (out) {
            fprintf(out, "{\"target\":%d,\"source\":%llu,\"intermediate\":%llu,"
                    "\"skipped\":%llu,\"seconds\":%.5f,\"failed\":%d,"
                    "\"width\":%d,\"height\":%d,\"interval\":%d,\"backend\":\"%s\"}\n", pink.fps,
                    (unsigned long long)pink.native, (unsigned long long)pink.extra,
                    (unsigned long long)pink.skipped, elapsed, pink.failed,
                    pink.width, pink.height, s_swap_interval,
#ifdef PINK_HAS_METAL
                    pink_metal_ready() ? "metal" : "opengl"
#else
                    "opengl"
#endif
                    );
            fclose(out);
        }
    }
}

static void pink_shutdown(void) {
    pink_stats();
    pink_release_images();
    if (pink.vao) p_glDeleteVertexArrays(1, &pink.vao);
    if (p_glDeleteProgram && pink.estimate) p_glDeleteProgram(pink.estimate);
    if (p_glDeleteProgram && pink.sample) p_glDeleteProgram(pink.sample);
}

static int pink_init(int w, int h) {
#ifdef PINK_HAS_METAL
    if (pink_metal_ready()) {
        if (!pink_metal_prepare(w, h)) return 0;
        pink.width = w;
        pink.height = h;
        pink.last = 0;
        return 1;
    }
#endif
    if (!pink.vao) {
        pink.estimate = build_program(pink_vertex, pink_motion);
        pink.sample = build_program(pink_vertex, pink_sample);
        if (!pink.estimate || !pink.sample) return 0;
        p_glGenVertexArrays(1, &pink.vao);
        GLuint programs[] = {pink.estimate, pink.sample};
        for (int i = 0; i < 2; ++i) {
            p_glUseProgram(programs[i]);
            p_glUniform1i(p_glGetUniformLocation(programs[i], "older"), 0);
            p_glUniform1i(p_glGetUniformLocation(programs[i], "newer"), 1);
        }
        p_glUniform1i(p_glGetUniformLocation(pink.sample, "flow"), 2);
        pink.phase = p_glGetUniformLocation(pink.sample, "phase");
    }
    pink_release_images();
    pink.width = w;
    pink.height = h;
    p_glActiveTexture(PSXGL_TEXTURE0);
    pink.previous = make_tex(GL_RGBA8, w, h, GL_RGBA, GL_UNSIGNED_BYTE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    pink.flow = make_tex(0x881A /* RGBA16F */, 128, 90, GL_RGBA, GL_FLOAT);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
    p_glGenFramebuffers(1, &pink.fbo);
    p_glBindFramebuffer_raw(PSXGL_DRAW_FRAMEBUFFER, pink.fbo);
    p_glFramebufferTexture2D(PSXGL_DRAW_FRAMEBUFFER, PSXGL_COLOR_ATTACHMENT0,
                             GL_TEXTURE_2D, pink.flow, 0);
    int ok = p_glCheckFramebufferStatus(PSXGL_DRAW_FRAMEBUFFER) == PSXGL_FRAMEBUFFER_COMPLETE;
    p_glBindFramebuffer_raw(PSXGL_DRAW_FRAMEBUFFER, 0);
    p_glUseProgram(0);
    return ok && pink.vao && pink.previous && pink.fbo && pink.flow;
}

static void pink_estimate(GLuint current) {
#ifdef PINK_HAS_METAL
    (void)current;
    if (pink_metal_ready()) { pink_metal_estimate(); return; }
#endif
    p_glBindVertexArray(pink.vao);
    p_glActiveTexture(PSXGL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, pink.previous);
    p_glActiveTexture(PSXGL_TEXTURE0 + 1);
    glBindTexture(GL_TEXTURE_2D, current);
    p_glBindFramebuffer_raw(PSXGL_DRAW_FRAMEBUFFER, pink.fbo);
    glViewport(0, 0, 128, 90);
    p_glUseProgram(pink.estimate);
    p_glUniform2f(p_glGetUniformLocation(pink.estimate, "pixel"),
                  (float)pink.height / (240.f * pink.width), 1.f / 240.f);
    glDrawArrays(GL_TRIANGLES, 0, 3);
    p_glBindFramebuffer_raw(PSXGL_DRAW_FRAMEBUFFER, 0);
    glViewport(0, 0, pink.width, pink.height);
    p_glActiveTexture(PSXGL_TEXTURE0 + 2);
    glBindTexture(GL_TEXTURE_2D, pink.flow);
    p_glUseProgram(pink.sample);
}

/* Fit the retained native/interpolated image into the current drawable
 * without stretching. 4:3 and 16:9 both keep square pixels; a resized
 * window letterboxes or pillarboxes the leftover bands. */
static void pink_fit_drawable(int src_w, int src_h, int *dst_w, int *dst_h,
                              int *x, int *y, int *w, int *h) {
    int ww = 0, wh = 0;
    SDL_GL_GetDrawableSize(s_win, &ww, &wh);
    if (ww < 1) ww = src_w;
    if (wh < 1) wh = src_h;
    pink_aspect_fit(src_w, src_h, ww, wh, x, y, w, h);
    if (dst_w) *dst_w = ww;
    if (dst_h) *dst_h = wh;
}

static void pink_draw_fitted(int src_w, int src_h) {
    int ww, wh, x, y, w, h;
    pink_fit_drawable(src_w, src_h, &ww, &wh, &x, &y, &w, &h);
    glViewport(0, 0, ww, wh);
    glClearColor(0.f, 0.f, 0.f, 1.f);
    glClear(GL_COLOR_BUFFER_BIT);
    glViewport(x, y, w, h);
}

static void pink_present(int slot, int w, int h) {
    const uint64_t now = SDL_GetPerformanceCounter();
    if (!pink.started) pink.started = now;
    pink.native++;
    if (pink.stats && (pink.native == 2 || pink.native % 60 == 0)) pink_stats();
#ifdef PINK_HAS_METAL
    if (pink_metal_ready()) {
        /* The slot is still bound for reading. Capture it before any swaps,
         * at its own size even if the window was resized meanwhile. */
        if (!pink_metal_capture(s_pts_w[slot], s_pts_h[slot])) {
            pink.last = 0;
            return;
        }
    }
#endif
    if (!pink.fps || pink.failed || w != s_pts_w[slot] || h != s_pts_h[slot] ||
        w < 64 || h < 64 || s_swap_interval != 0) {
        pink.last = 0;
        return;
    }
    if (pink.width != w || pink.height != h) {
        if (!pink_init(w, h)) { pink.failed = 1; return; }
    }
    /* Hold the final image by less than a guest tick. Optional swaps have
     * their own clock. Never carry a late deadline into the next pair. */
    const uint64_t period = (uint64_t)(pink.frequency / 59.94);
    const uint64_t step = pink.fps > 0 ? pink.frequency / pink.fps : 0;
    const uint64_t end = now + period - (step ? step * 4 / 5 : period / 8);
    if (!pink.last || now - pink.last < period / 2 || now - pink.last > period * 3 / 2) {
        pink.next = end + step;
    } else {
        uint64_t tick = now;
        if (step && pink.next + step / 2 < now) {
            pink.skipped++;
            pink.next = now;
        }
        int drew = 0;
        while (step ? pink.next + step / 2 < end : tick < end) {
            if (!drew) pink_estimate(s_pts_tex[slot]);
            const uint64_t target = step ? pink.next : tick;
            float alpha = 1.f - (float)(end - target) / (float)period;
#ifdef PINK_HAS_METAL
            if (pink_metal_ready()) {
                if (step) psx_host_wait_until(target, pink.frequency, period);
                pink_metal_draw_phase(alpha);
            }
            else
#endif
            {
            pink_draw_fitted(w, h);
            p_glUniform1f(pink.phase, alpha);
            glDrawArrays(GL_TRIANGLES, 0, 3);
            if (step) psx_host_wait_until(target, pink.frequency, period);
            }
            gl_window_swap();
            if (!step) glFinish();  /* bound the GPU queue in unlocked mode */
            pink.extra++;
            drew = 1;
            pink.next += step;
            tick = SDL_GetPerformanceCounter();
            if (tick >= end) break;
            if (step && tick > pink.next + step / 2) {
                ++pink.skipped;
                pink.next = tick;
            }
        }
        if (drew) {
#ifdef PINK_HAS_METAL
            if (!pink_metal_ready())
#endif
            {
            p_glUseProgram(0);
            p_glBindVertexArray(0);
            glBindTexture(GL_TEXTURE_2D, 0);
            p_glActiveTexture(PSXGL_TEXTURE0 + 1);
            glBindTexture(GL_TEXTURE_2D, 0);
            {
                int ww, wh, x, y, dw, dh;
                pink_fit_drawable(w, h, &ww, &wh, &x, &y, &dw, &dh);
                glViewport(0, 0, ww, wh);
                glClearColor(0.f, 0.f, 0.f, 1.f);
                glClear(GL_COLOR_BUFFER_BIT);
                p_glBlitFramebuffer(0, 0, w, h, x, y, x + dw, y + dh,
                                    GL_COLOR_BUFFER_BIT, GL_LINEAR);
            }
            }
        }
        if (step) {
            psx_host_wait_until(pink.next, pink.frequency, period);
            pink.next += step;
        }
    }
    /* The read framebuffer still holds the unmodified PSXRecomp slot. */
#ifdef PINK_HAS_METAL
    if (pink_metal_ready()) {
        /* The final swap presents this slot and advances Metal history. */
        pink.last = now;
        return;
    }
#endif
    p_glActiveTexture(PSXGL_TEXTURE0);
    glBindTexture(GL_TEXTURE_2D, pink.previous);
    glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, w, h);
    glBindTexture(GL_TEXTURE_2D, 0);
    pink.last = now;
}
