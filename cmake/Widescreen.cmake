# Keep the pinned engine pristine. Widescreen is mod-owned in this PSXRecomp
# revision, so the title re-opens the 4:3 / 16:9 launcher row and applies
# PINK_ASPECT after settings resolution.
set(runtime_main "${PSXRECOMP_ROOT}/runtime/src/main.cpp")
set(local_main "${CMAKE_CURRENT_BINARY_DIR}/pink_main.cpp")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${runtime_main}")
file(READ "${runtime_main}" main_cpp)

function(replace_once haystack_var marker replacement)
    set(haystack "${${haystack_var}}")
    string(FIND "${haystack}" "${marker}" pos)
    string(FIND "${haystack}" "${marker}" last REVERSE)
    if(pos LESS 0 OR NOT pos EQUAL last)
        message(FATAL_ERROR "Unexpected PSXRecomp runtime at ${marker}")
    endif()
    string(REPLACE "${marker}" "${replacement}" haystack "${haystack}")
    set(${haystack_var} "${haystack}" PARENT_SCOPE)
endfunction()

replace_once(main_cpp "constexpr bool ws_offered = false;"
             "constexpr bool ws_offered = true;")
replace_once(main_cpp "        gi->aspect_mask = 0;"
             "        gi->aspect_mask = 3; /* 4:3 and 16:9 */")
replace_once(main_cpp
    "    apply_display_aspect();\n    if (wider(g_output, g_picture)) {"
    "    pink_apply_display_aspect();\n    apply_display_aspect();\n    if (wider(g_output, g_picture)) {")
replace_once(main_cpp
    "static void apply_display_aspect() {"
    "extern \"C\" void pink_apply_display_aspect(void);\nstatic void apply_display_aspect() {")
# This title builds with PSX_MAX_PLAYERS=1. The upstream diagnostics
# unconditionally read the second slot when describing the launcher.
replace_once(main_cpp "        g_players[1].kind," [=[
#if PSX_MAX_PLAYERS > 1
        g_players[1].kind,
#else
        -1,
#endif]=])
file(CONFIGURE OUTPUT "${local_main}" CONTENT "@main_cpp@" @ONLY)

get_target_property(runtime_sources psx-runtime SOURCES)
list(FIND runtime_sources "${runtime_main}" main_idx)
if(main_idx LESS 0)
    # Some generators store the absolute path after title setup.
    get_filename_component(runtime_main_abs "${runtime_main}" ABSOLUTE)
    list(FIND runtime_sources "${runtime_main_abs}" main_idx)
    if(main_idx LESS 0)
        message(FATAL_ERROR "Expected runtime/src/main.cpp in the title sources")
    endif()
    set(runtime_main "${runtime_main_abs}")
endif()
list(REMOVE_ITEM runtime_sources "${runtime_main}")
set_property(TARGET psx-runtime PROPERTY SOURCES "${runtime_sources}" "${local_main}")
set_source_files_properties("${local_main}" PROPERTIES
    INCLUDE_DIRECTORIES "${PSXRECOMP_ROOT}/runtime/src;${PSXRECOMP_ROOT}/runtime/include;${CMAKE_CURRENT_SOURCE_DIR}/src")

# Dialogue mattes are full-width black primitives in the original viewport.
# Expand only the matte, keeping portraits, prompts and text at their guest X.
set(runtime_gpu "${PSXRECOMP_ROOT}/runtime/src/gpu.c")
set(local_gpu "${CMAKE_CURRENT_BINARY_DIR}/pink_gpu.c")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${runtime_gpu}")
file(READ "${runtime_gpu}" gpu_c)
replace_once(gpu_c "static void gp0_exec_mono_quad(void) {"
    "#include \"pink_aspect.h\"\nstatic void gp0_exec_mono_quad(void) {")
replace_once(gpu_c "    int radial_mask=ws_nw_radial_mask_transform(vx,vy);\n    int screen_mask=" [=[
    if (!color && !semi_trans && ws_native_wide_active())
        pink_widen_dialogue(vx, vy, ws_disp_w(), ws_nw_offset());
    int radial_mask=ws_nw_radial_mask_transform(vx,vy);
    int screen_mask=]=])
file(CONFIGURE OUTPUT "${local_gpu}" CONTENT "@gpu_c@" @ONLY)
get_target_property(runtime_sources psx-runtime SOURCES)
list(FIND runtime_sources "${runtime_gpu}" gpu_idx)
if(gpu_idx LESS 0)
    message(FATAL_ERROR "Expected runtime/src/gpu.c in the title sources")
endif()
list(REMOVE_ITEM runtime_sources "${runtime_gpu}")
set_property(TARGET psx-runtime PROPERTY SOURCES "${runtime_sources}" "${local_gpu}")
set_source_files_properties("${local_gpu}" PROPERTIES
    C_STANDARD 11 INCLUDE_DIRECTORIES "${PSXRECOMP_ROOT}/runtime/src;${CMAKE_CURRENT_SOURCE_DIR}/src")
