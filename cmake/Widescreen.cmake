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
