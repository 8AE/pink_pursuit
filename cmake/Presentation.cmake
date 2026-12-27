set(renderer_dir "${PSXRECOMP_ROOT}/runtime/src")
set(renderer "${renderer_dir}/gpu_gl_renderer.c")
set(local_renderer "${CMAKE_CURRENT_BINARY_DIR}/pink_gl_renderer.c")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${renderer}")
file(READ "${renderer}" gl)

# Wire the small lifecycle hooks next to the existing pre-swap callback.
# Stop on an incompatible upstream change instead of silently losing the feature.
function(insert_before marker addition)
    string(FIND "${gl}" "${marker}" pos)
    string(FIND "${gl}" "${marker}" last REVERSE)
    if(pos LESS 0 OR NOT pos EQUAL last)
        message(FATAL_ERROR "Unexpected PSXRecomp renderer at ${marker}")
    endif()
    string(REPLACE "${marker}" "${addition}\n${marker}" gl "${gl}")
    set(gl "${gl}" PARENT_SCOPE)
endfunction()
insert_before("static int pt_cb_ctx(" "#include \"pink_present.inc\"")
insert_before("    if (!pt_start(&c))" "    pink_configure();")
insert_before("    for (int i = 0; i < PT_MAX_SLOTS; i++) {\n        if (s_ptp_fbo[i])"
              "    pink_shutdown();")
insert_before("#ifdef GL_PRESENT_THREAD_TEST_HOOK" "    pink_present(slot, ww, wh);")
if(APPLE)
    # Own the Cocoa overlay on the window thread for the GL context's
    # lifetime. A worker must never wait on the main queue during a join.
    insert_before("int gl_renderer_init_context(SDL_Window *win)" "#include \"pink_metal.h\"")
    insert_before("    return 1;\n}\n\n/* Set the GL swap interval" "    pink_metal_init(win);")
    insert_before("    presentation_gpu_shutdown();" "    pink_metal_shutdown();")
    insert_before("    const Uint64 swap_t0 = SDL_GetPerformanceCounter();"
                  "#ifdef PINK_HAS_METAL\n    pink_metal_swap(s_win);\n#endif")
endif()
file(CONFIGURE OUTPUT "${local_renderer}" CONTENT "@gl@" @ONLY)

get_target_property(sources psx-runtime SOURCES)
list(FIND sources "${renderer}" idx)
if(idx LESS 0)
    message(FATAL_ERROR "Expected the OpenGL backend in the title sources")
endif()
list(REMOVE_ITEM sources "${renderer}")
set_property(TARGET psx-runtime PROPERTY SOURCES "${sources}" "${local_renderer}")
set_source_files_properties("${local_renderer}" PROPERTIES
    C_STANDARD 11 INCLUDE_DIRECTORIES "${renderer_dir};${CMAKE_CURRENT_SOURCE_DIR}/src")

# Apple hosts present through Metal. GPU rasterization stays on the pinned
# OpenGL backend. Direct and threaded swaps share one CAMetalLayer.
if(APPLE)
    enable_language(OBJCXX)
    set(metal_presenter "${CMAKE_CURRENT_SOURCE_DIR}/src/pink_metal.mm")
    if(NOT EXISTS "${metal_presenter}")
        message(FATAL_ERROR "Expected the macOS Metal presenter at ${metal_presenter}")
    endif()
    target_sources(psx-runtime PRIVATE "${metal_presenter}")
    set_source_files_properties("${metal_presenter}" PROPERTIES
        COMPILE_FLAGS "-fobjc-arc"
        INCLUDE_DIRECTORIES "${CMAKE_CURRENT_SOURCE_DIR}/src")
    target_compile_definitions(psx-runtime PRIVATE PINK_HAS_METAL=1)
    set_property(SOURCE "${local_renderer}" APPEND PROPERTY COMPILE_DEFINITIONS PINK_HAS_METAL=1)
    target_link_libraries(psx-runtime PRIVATE
        "-framework Metal" "-framework QuartzCore" "-framework Cocoa" "-framework Foundation" "-framework OpenGL")
    set_target_properties(psx-runtime PROPERTIES
        BUILD_RPATH "@executable_path"
        INSTALL_RPATH "@executable_path")
endif()
