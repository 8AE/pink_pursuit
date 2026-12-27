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
