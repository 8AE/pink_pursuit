cmake_minimum_required(VERSION 3.20)
project(PinkPursuit LANGUAGES C CXX)
if(APPLE)
    enable_language(OBJCXX)
endif()

set(PSXRECOMP_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/psxrecomp" CACHE PATH "PSXRecomp source tree")
include("${CMAKE_CURRENT_SOURCE_DIR}/cmake/MacStandalone.cmake")
include("${PSXRECOMP_ROOT}/cmake/PsxTitle.cmake")
psxrecomp_add_title()

# Keep the pinned engine pristine. Only the present thread sees the new
# samples. The simulation, audio mixer and native PS1 frame stay untouched.
include(cmake/Presentation.cmake)
include(cmake/Widescreen.cmake)
