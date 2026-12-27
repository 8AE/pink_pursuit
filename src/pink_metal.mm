/* Apple Metal presenter for Pink Pursuit on macOS.
 *
 * PlayStation GPU work stays on the pinned OpenGL backend. Completed frames
 * are read from the GL window, optionally motion-interpolated with Metal
 * shaders, and shown through a CAMetalLayer. Hidden windows keep an offscreen
 * Metal target so smoke and bench runs still exercise the Metal path. */

#define GL_SILENCE_DEPRECATION 1
#import <Cocoa/Cocoa.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>
#import <OpenGL/gl3.h>
#import <SDL3/SDL.h>
#import <dispatch/dispatch.h>

#include "pink_metal.h"
#include "pink_aspect.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const char *kPinkMetalShader = R"MSL(
#include <metal_stdlib>
using namespace metal;

struct VSOut {
    float4 position [[position]];
    float2 uv;
};

vertex VSOut pink_vs(uint vid [[vertex_id]]) {
    float2 uv = float2((vid << 1) & 2, vid & 2);
    VSOut out;
    out.uv = uv;
    out.position = float4(uv * 2.0 - 1.0, 0.0, 1.0);
    return out;
}

fragment float4 pink_blit(VSOut in [[stage_in]],
                          texture2d<float> image [[texture(0)]]) {
    constexpr sampler s(coord::normalized, filter::linear, address::clamp_to_edge);
    return float4(image.sample(s, in.uv).rgb, 1.0);
}

fragment float4 pink_motion(VSOut in [[stage_in]],
                            texture2d<float> older [[texture(0)]],
                            texture2d<float> newer [[texture(1)]],
                            constant float2 &pixel [[buffer(0)]]) {
    constexpr sampler s(coord::normalized, filter::linear, address::clamp_to_edge);
    float2 uv = in.uv;
    auto cost = [&](float2 delta) {
        float2 offset = delta * pixel * 0.5;
        float error = 0.0;
        for (int y = -1; y <= 1; ++y) {
            for (int x = -1; x <= 1; ++x) {
                float2 p = uv + float2(x, y) * pixel * 1.75;
                float3 diff = older.sample(s, p - offset).rgb
                            - newer.sample(s, p + offset).rgb;
                error += dot(abs(diff), float3(0.30, 0.55, 0.15));
            }
        }
        return error / 9.0 + dot(delta, delta) * 0.00012;
    };
    float2 best = float2(0.0);
    float score = cost(best);
    if (score > 0.009) {
        for (int x = -10; x <= 10; ++x) {
            float2 d = float2(x, 0);
            float sCost = cost(d);
            if (sCost < score) { score = sCost; best = d; }
        }
        for (int y = -6; y <= 6; ++y) {
            float2 d = float2(best.x, y);
            float sCost = cost(d);
            if (sCost < score) { score = sCost; best = d; }
        }
    }
    float confidence = 1.0 - smoothstep(0.04, 0.13, score);
    return float4(best * pixel, confidence, 1.0);
}

fragment float4 pink_sample(VSOut in [[stage_in]],
                            texture2d<float> older [[texture(0)]],
                            texture2d<float> newer [[texture(1)]],
                            texture2d<float> flow [[texture(2)]],
                            constant float &phase [[buffer(0)]]) {
    constexpr sampler s(coord::normalized, filter::linear, address::clamp_to_edge);
    float2 uv = in.uv;
    float3 a = older.sample(s, uv).rgb;
    float3 b = newer.sample(s, uv).rgb;
    float3 motion = flow.sample(s, uv).xyz;
    float3 left = older.sample(s, uv - motion.xy * phase).rgb;
    float3 right = newer.sample(s, uv + motion.xy * (1.0 - phase)).rgb;
    float similarity = 1.0 - smoothstep(0.14, 0.42, length(left - right));
    float moving = smoothstep(0.01, 0.06, length(a - b));
    float3 nearest = phase < 0.5 ? a : b;
    float3 mixed = mix(nearest, mix(left, right, phase), motion.z * moving * similarity);
    return float4(mixed, 1.0);
}
)MSL";

struct PinkMetal {
    SDL_Window *window;
    void *device;
    void *queue;
    void *library;
    void *blit;
    void *motion;
    void *sample;
    void *layer;
    void *overlay;
    void *previous;
    void *current;
    void *flow;
    void *offscreen;
    uint8_t *pixels;
    int width, height, drawable_w, drawable_h;
    int ready, logged, captured, hold;
    char device_name[128];
};

static PinkMetal metal;

static id<MTLDevice> Device(void) { return (__bridge id<MTLDevice>)metal.device; }
static id<MTLCommandQueue> Queue(void) { return (__bridge id<MTLCommandQueue>)metal.queue; }
static CAMetalLayer *Layer(void) { return (__bridge CAMetalLayer *)metal.layer; }

static void release_obj(void **slot) {
    if (*slot) {
        CFRelease(*slot);
        *slot = NULL;
    }
}

static id<MTLTexture> make_tex(MTLPixelFormat format, int w, int h, BOOL render) {
    MTLTextureDescriptor *desc = [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:format
                                                                                 width:(NSUInteger)w
                                                                                height:(NSUInteger)h
                                                                             mipmapped:NO];
    desc.usage = MTLTextureUsageShaderRead | (render ? MTLTextureUsageRenderTarget : 0);
    /* CPU uploads through replaceRegion need Shared storage on Apple Silicon. */
    desc.storageMode = render ? MTLStorageModePrivate : MTLStorageModeShared;
    return [Device() newTextureWithDescriptor:desc];
}

static void log_nserror(const char *what, NSError *error) {
    const char *detail = error ? error.localizedDescription.UTF8String : NULL;
    fprintf(stdout, "Pink Pursuit: %s: %s\n", what, detail ? detail : "unknown error");
}

static id<MTLRenderPipelineState> make_pipeline_for(id<MTLDevice> device, id<MTLLibrary> library,
                                                    NSString *fragment, MTLPixelFormat format) {
    NSError *error = nil;
    id<MTLFunction> vs = [library newFunctionWithName:@"pink_vs"];
    id<MTLFunction> fs = [library newFunctionWithName:fragment];
    if (!vs || !fs) {
        fprintf(stdout, "Pink Pursuit: Metal pipeline %s is missing a shader function\n",
                fragment.UTF8String);
        return nil;
    }
    MTLRenderPipelineDescriptor *desc = [MTLRenderPipelineDescriptor new];
    desc.vertexFunction = vs;
    desc.fragmentFunction = fs;
    desc.colorAttachments[0].pixelFormat = format;
    id<MTLRenderPipelineState> pipeline = [device newRenderPipelineStateWithDescriptor:desc error:&error];
    if (!pipeline) {
        char what[96];
        snprintf(what, sizeof what, "Metal pipeline %s failed", fragment.UTF8String);
        log_nserror(what, error);
    }
    return pipeline;
}

static id<MTLRenderPipelineState> make_pipeline(NSString *fragment, MTLPixelFormat format) {
    return make_pipeline_for(Device(), (__bridge id<MTLLibrary>)metal.library, fragment, format);
}

static void on_main(void (^block)(void)) {
    if ([NSThread isMainThread]) block();
    else dispatch_sync(dispatch_get_main_queue(), block);
}

static int attach_layer(SDL_Window *window) {
    __block int attached = 0;
    on_main(^{
        @autoreleasepool {
            NSWindow *nswindow = (__bridge NSWindow *)SDL_GetPointerProperty(
                SDL_GetWindowProperties(window), SDL_PROP_WINDOW_COCOA_WINDOW_POINTER, NULL);
            if (!nswindow) return;
            NSView *view = nswindow.contentView;
            if (!view) return;
            CAMetalLayer *layer = [CAMetalLayer layer];
            layer.device = Device();
            layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
            layer.framebufferOnly = NO;
            layer.opaque = YES;
            NSView *overlay = [[NSView alloc] initWithFrame:view.bounds];
            overlay.wantsLayer = YES;
            overlay.layer = layer;
            overlay.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
            [view addSubview:overlay];
            metal.layer = (void *)CFBridgingRetain(layer);
            metal.overlay = (void *)CFBridgingRetain(overlay);
            attached = 1;
        }
    });
    return attached;
}

int pink_metal_init(SDL_Window *window) {
    if (metal.ready) return 1;
    if (!window) return 0;
    @autoreleasepool {
        memset(&metal, 0, sizeof metal);
        metal.window = window;
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) {
            fprintf(stdout, "Pink Pursuit: Metal device unavailable; keeping OpenGL presentation\n");
            return 0;
        }
        metal.device = (void *)CFBridgingRetain(device);
        metal.queue = (void *)CFBridgingRetain([device newCommandQueue]);
        NSError *error = nil;
        id<MTLLibrary> library = [device newLibraryWithSource:[NSString stringWithUTF8String:kPinkMetalShader]
                                                     options:nil
                                                       error:&error];
        if (!library) {
            log_nserror("Metal shader compile failed", error);
            pink_metal_shutdown();
            return 0;
        }
        metal.library = (void *)CFBridgingRetain(library);
        metal.blit = (void *)CFBridgingRetain(make_pipeline(@"pink_blit", MTLPixelFormatBGRA8Unorm));
        metal.motion = (void *)CFBridgingRetain(make_pipeline(@"pink_motion", MTLPixelFormatRGBA16Float));
        metal.sample = (void *)CFBridgingRetain(make_pipeline(@"pink_sample", MTLPixelFormatBGRA8Unorm));
        if (!metal.queue || !metal.blit || !metal.motion || !metal.sample || !attach_layer(window)) {
            fprintf(stdout, "Pink Pursuit: Metal presenter setup failed; keeping OpenGL presentation\n");
            pink_metal_shutdown();
            return 0;
        }
        snprintf(metal.device_name, sizeof metal.device_name, "%s", device.name.UTF8String);
        metal.ready = 1;
        fprintf(stdout, "psxrecomp: presenter = metal (%s)\n", metal.device_name);
        fflush(stdout);
        return 1;
    }
}

void pink_metal_shutdown(void) {
    if (metal.overlay) {
        on_main(^{
            NSView *overlay = (__bridge NSView *)metal.overlay;
            [overlay removeFromSuperview];
        });
    }
    release_obj(&metal.previous);
    release_obj(&metal.current);
    release_obj(&metal.flow);
    release_obj(&metal.offscreen);
    release_obj(&metal.blit);
    release_obj(&metal.motion);
    release_obj(&metal.sample);
    release_obj(&metal.library);
    release_obj(&metal.queue);
    release_obj(&metal.device);
    release_obj(&metal.layer);
    release_obj(&metal.overlay);
    free(metal.pixels);
    memset(&metal, 0, sizeof metal);
}

int pink_metal_ready(void) { return metal.ready; }

const char *pink_metal_device_name(void) {
    return metal.ready ? metal.device_name : "";
}

static int targets_ready(int width, int height) {
    return metal.previous && metal.current && metal.flow && metal.pixels
        && metal.width == width && metal.height == height;
}

static int ensure_targets(int width, int height) {
    if (width < 1 || height < 1) return 0;
    if (targets_ready(width, height)) return 1;
    release_obj(&metal.previous);
    release_obj(&metal.current);
    release_obj(&metal.flow);
    metal.captured = 0;
    metal.width = 0;
    metal.height = 0;
    id<MTLTexture> previous = make_tex(MTLPixelFormatRGBA8Unorm, width, height, NO);
    id<MTLTexture> current = make_tex(MTLPixelFormatRGBA8Unorm, width, height, NO);
    id<MTLTexture> flow = make_tex(MTLPixelFormatRGBA16Float, 128, 90, YES);
    size_t bytes = (size_t)width * (size_t)height * 4u;
    uint8_t *pixels = (uint8_t *)realloc(metal.pixels, bytes);
    if (!previous || !current || !flow || !pixels) {
        if (pixels) metal.pixels = pixels;
        return 0;
    }
    metal.previous = (void *)CFBridgingRetain(previous);
    metal.current = (void *)CFBridgingRetain(current);
    metal.flow = (void *)CFBridgingRetain(flow);
    metal.pixels = pixels;
    metal.width = width;
    metal.height = height;
    return 1;
}

int pink_metal_prepare(int width, int height) {
    return metal.ready && ensure_targets(width, height);
}

int pink_metal_capture(int width, int height) {
    if (!metal.ready || !ensure_targets(width, height) || !metal.pixels || !metal.current) return 0;
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadPixels(0, 0, width, height, GL_RGBA, GL_UNSIGNED_BYTE, metal.pixels);
    id<MTLTexture> current = (__bridge id<MTLTexture>)metal.current;
    MTLRegion region = MTLRegionMake2D(0, 0, (NSUInteger)width, (NSUInteger)height);
    [current replaceRegion:region mipmapLevel:0 withBytes:metal.pixels bytesPerRow:(NSUInteger)width * 4u];
    metal.captured = 1;
    return 1;
}

static void encode_fullscreen(id<MTLRenderCommandEncoder> enc, id<MTLRenderPipelineState> pipeline) {
    [enc setRenderPipelineState:pipeline];
    [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
}

static id<MTLTexture> ensure_offscreen(int width, int height) {
    if (metal.offscreen && metal.drawable_w == width && metal.drawable_h == height)
        return (__bridge id<MTLTexture>)metal.offscreen;
    release_obj(&metal.offscreen);
    metal.offscreen = (void *)CFBridgingRetain(make_tex(MTLPixelFormatBGRA8Unorm, width, height, YES));
    metal.drawable_w = width;
    metal.drawable_h = height;
    return (__bridge id<MTLTexture>)metal.offscreen;
}

static void present_texture(id<MTLTexture> source, id<MTLRenderPipelineState> pipeline,
                            void (^bind)(id<MTLRenderCommandEncoder>)) {
    if (!metal.ready || !source) return;
    @autoreleasepool {
        int ww = metal.width, wh = metal.height;
        SDL_GetWindowSizeInPixels(metal.window, &ww, &wh);
        if (ww < 1) ww = metal.width;
        if (wh < 1) wh = metal.height;
        CAMetalLayer *layer = Layer();
        layer.drawableSize = CGSizeMake(ww, wh);
        id<CAMetalDrawable> drawable = [layer nextDrawable];
        id<MTLTexture> target = drawable ? drawable.texture : ensure_offscreen(ww, wh);
        if (!target) return;

        MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
        pass.colorAttachments[0].texture = target;
        pass.colorAttachments[0].loadAction = MTLLoadActionClear;
        pass.colorAttachments[0].storeAction = MTLStoreActionStore;
        pass.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 1);
        id<MTLCommandBuffer> cmd = [Queue() commandBuffer];
        id<MTLRenderCommandEncoder> enc = [cmd renderCommandEncoderWithDescriptor:pass];
        /* Keep the captured frame's proportions. A 4:3 picture in a 16:9 window
         * pillarboxes; a 16:9 picture in a taller window letterboxes. */
        int src_w = metal.width > 0 ? metal.width : ww;
        int src_h = metal.height > 0 ? metal.height : wh;
        int dx = 0, dy = 0, dw = ww, dh = wh;
        pink_aspect_fit(src_w, src_h, ww, wh, &dx, &dy, &dw, &dh);
        MTLViewport viewport = {
            (double)dx, (double)dy, (double)dw, (double)dh, 0.0, 1.0
        };
        [enc setViewport:viewport];
        if (bind) bind(enc);
        encode_fullscreen(enc, pipeline);
        [enc endEncoding];
        if (drawable) [cmd presentDrawable:drawable];
        [cmd commit];
        [cmd waitUntilCompleted];
        if (!metal.logged) {
            metal.logged = 1;
            fprintf(stdout, "psxrecomp: metal present %dx%d source=%dx%d dest=%dx%d+%d+%d drawable=%s\n",
                    ww, wh, src_w, src_h, dw, dh, dx, dy, drawable ? "yes" : "offscreen");
            fflush(stdout);
        }
    }
}

void pink_metal_estimate(void) {
    if (!metal.ready || !metal.captured) return;
    @autoreleasepool {
        id<MTLTexture> flow = (__bridge id<MTLTexture>)metal.flow;
        MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
        pass.colorAttachments[0].texture = flow;
        pass.colorAttachments[0].loadAction = MTLLoadActionDontCare;
        pass.colorAttachments[0].storeAction = MTLStoreActionStore;
        id<MTLCommandBuffer> cmd = [Queue() commandBuffer];
        id<MTLRenderCommandEncoder> enc = [cmd renderCommandEncoderWithDescriptor:pass];
        [enc setRenderPipelineState:(__bridge id<MTLRenderPipelineState>)metal.motion];
        [enc setFragmentTexture:(__bridge id<MTLTexture>)metal.previous atIndex:0];
        [enc setFragmentTexture:(__bridge id<MTLTexture>)metal.current atIndex:1];
        float pixel[2] = {(float)metal.height / (240.f * (float)metal.width), 1.f / 240.f};
        [enc setFragmentBytes:pixel length:sizeof pixel atIndex:0];
        [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        [enc endEncoding];
        [cmd commit];
        [cmd waitUntilCompleted];
    }
}

void pink_metal_draw_phase(float phase) {
    present_texture((__bridge id<MTLTexture>)metal.current,
                    (__bridge id<MTLRenderPipelineState>)metal.sample,
                    ^(id<MTLRenderCommandEncoder> enc) {
        [enc setFragmentTexture:(__bridge id<MTLTexture>)metal.previous atIndex:0];
        [enc setFragmentTexture:(__bridge id<MTLTexture>)metal.current atIndex:1];
        [enc setFragmentTexture:(__bridge id<MTLTexture>)metal.flow atIndex:2];
        [enc setFragmentBytes:&phase length:sizeof phase atIndex:0];
    });
    metal.hold = 1;
}

void pink_metal_hold_interpolated(void) { metal.hold = 1; }

void pink_metal_present_native(void) {
    if (!metal.ready || !metal.captured) return;
    present_texture((__bridge id<MTLTexture>)metal.current,
                    (__bridge id<MTLRenderPipelineState>)metal.blit,
                    ^(id<MTLRenderCommandEncoder> enc) {
        [enc setFragmentTexture:(__bridge id<MTLTexture>)metal.current atIndex:0];
    });
}

void pink_metal_store_previous(void) {
    if (!metal.ready || !metal.captured) return;
    @autoreleasepool {
        id<MTLTexture> previous = (__bridge id<MTLTexture>)metal.previous;
        id<MTLTexture> current = (__bridge id<MTLTexture>)metal.current;
        id<MTLCommandBuffer> cmd = [Queue() commandBuffer];
        id<MTLBlitCommandEncoder> blit = [cmd blitCommandEncoder];
        [blit copyFromTexture:current toTexture:previous];
        [blit endEncoding];
        [cmd commit];
        [cmd waitUntilCompleted];
    }
}

int pink_metal_orientation_self_test(void) {
    @autoreleasepool {
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (!device) return 0;
        NSError *error = nil;
        id<MTLLibrary> library = [device newLibraryWithSource:[NSString stringWithUTF8String:kPinkMetalShader]
                                                     options:nil
                                                       error:&error];
        if (!library) {
            log_nserror("Metal shader compile failed", error);
            return 0;
        }
        id<MTLRenderPipelineState> blit = make_pipeline_for(device, library, @"pink_blit",
                                                            MTLPixelFormatBGRA8Unorm);
        id<MTLRenderPipelineState> motion = make_pipeline_for(device, library, @"pink_motion",
                                                              MTLPixelFormatRGBA16Float);
        id<MTLCommandQueue> queue = [device newCommandQueue];
        if (!blit || !motion || !queue) return 0;

        const int width = 8, height = 8;
        uint8_t gl_rgba[8 * 8 * 4];
        for (int y = 0; y < height; ++y) {
            for (int x = 0; x < width; ++x) {
                uint8_t *pixel = gl_rgba + ((y * width) + x) * 4;
                /* glReadPixels stores row 0 as the bottom of the image. */
                int top = y >= height / 2;
                pixel[0] = top ? 255 : 0;
                pixel[1] = 0;
                pixel[2] = top ? 0 : 255;
                pixel[3] = 255;
            }
        }

        MTLTextureDescriptor *src_desc =
            [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA8Unorm
                                                               width:(NSUInteger)width
                                                              height:(NSUInteger)height
                                                           mipmapped:NO];
        src_desc.usage = MTLTextureUsageShaderRead;
        src_desc.storageMode = MTLStorageModeShared;
        id<MTLTexture> image = [device newTextureWithDescriptor:src_desc];
        MTLTextureDescriptor *dst_desc =
            [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                               width:(NSUInteger)width
                                                              height:(NSUInteger)height
                                                           mipmapped:NO];
        dst_desc.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
        dst_desc.storageMode = MTLStorageModeShared;
        id<MTLTexture> target = [device newTextureWithDescriptor:dst_desc];
        if (!image || !target) return 0;
        [image replaceRegion:MTLRegionMake2D(0, 0, (NSUInteger)width, (NSUInteger)height)
                 mipmapLevel:0
                   withBytes:gl_rgba
                 bytesPerRow:(NSUInteger)width * 4u];

        MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
        pass.colorAttachments[0].texture = target;
        pass.colorAttachments[0].loadAction = MTLLoadActionClear;
        pass.colorAttachments[0].storeAction = MTLStoreActionStore;
        pass.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 1);
        id<MTLCommandBuffer> cmd = [queue commandBuffer];
        id<MTLRenderCommandEncoder> enc = [cmd renderCommandEncoderWithDescriptor:pass];
        [enc setRenderPipelineState:blit];
        [enc setFragmentTexture:image atIndex:0];
        [enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        [enc endEncoding];
        [cmd commit];
        [cmd waitUntilCompleted];

        uint8_t presented[8 * 8 * 4];
        [target getBytes:presented
             bytesPerRow:(NSUInteger)width * 4u
              fromRegion:MTLRegionMake2D(0, 0, (NSUInteger)width, (NSUInteger)height)
             mipmapLevel:0];
        /* Metal readback row 0 is the top of the presented image. */
        const uint8_t *top = presented + ((1 * width) + 4) * 4;
        const uint8_t *bottom = presented + (((height - 2) * width) + 4) * 4;
        int top_is_red = top[2] > 200 && top[0] < 40;
        int bottom_is_blue = bottom[0] > 200 && bottom[2] < 40;
        if (!top_is_red || !bottom_is_blue) return 0;

        /* Motion writes an RGBA16Float field. A BGRA8 pipeline cannot bind here. */
        MTLTextureDescriptor *flow_desc =
            [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatRGBA16Float
                                                               width:128
                                                              height:90
                                                           mipmapped:NO];
        flow_desc.usage = MTLTextureUsageRenderTarget | MTLTextureUsageShaderRead;
        flow_desc.storageMode = MTLStorageModePrivate;
        id<MTLTexture> flow = [device newTextureWithDescriptor:flow_desc];
        if (!flow) return 0;
        MTLRenderPassDescriptor *motion_pass = [MTLRenderPassDescriptor renderPassDescriptor];
        motion_pass.colorAttachments[0].texture = flow;
        motion_pass.colorAttachments[0].loadAction = MTLLoadActionDontCare;
        motion_pass.colorAttachments[0].storeAction = MTLStoreActionStore;
        id<MTLCommandBuffer> motion_cmd = [queue commandBuffer];
        id<MTLRenderCommandEncoder> motion_enc = [motion_cmd renderCommandEncoderWithDescriptor:motion_pass];
        if (!motion_enc) return 0;
        [motion_enc setRenderPipelineState:motion];
        [motion_enc setFragmentTexture:image atIndex:0];
        [motion_enc setFragmentTexture:image atIndex:1];
        float pixel[2] = {1.f / 240.f, 1.f / 240.f};
        [motion_enc setFragmentBytes:pixel length:sizeof pixel atIndex:0];
        [motion_enc drawPrimitives:MTLPrimitiveTypeTriangle vertexStart:0 vertexCount:3];
        [motion_enc endEncoding];
        [motion_cmd commit];
        [motion_cmd waitUntilCompleted];
        return motion_cmd.status == MTLCommandBufferStatusCompleted;
    }
}

int pink_metal_swap(SDL_Window *window) {
    if (!window) return 0;
    if (!metal.ready && !pink_metal_init(window)) return 0;
    if (metal.hold) {
        metal.hold = 0;
        return 1;
    }
    int ww = 0, wh = 0;
    SDL_GetWindowSizeInPixels(window, &ww, &wh);
    GLint read_fbo = 0;
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &read_fbo);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
    int ok = pink_metal_capture(ww, wh);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, (GLuint)read_fbo);
    if (!ok) return 0;
    pink_metal_present_native();
    pink_metal_store_previous();
    return 1;
}
