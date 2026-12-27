# macOS player builds should not pick up Homebrew shared libraries.
# Hide those prefixes so psxrecomp FetchContents its pinned static SDL3
# and the launcher skips optional FreeType/HarfBuzz/OpenSSL dylibs.
if(APPLE)
    list(APPEND CMAKE_IGNORE_PREFIX_PATH "/opt/homebrew" "/usr/local")
    set(CMAKE_DISABLE_FIND_PACKAGE_SDL3 TRUE)
    set(CMAKE_DISABLE_FIND_PACKAGE_Freetype TRUE)
    set(CMAKE_DISABLE_FIND_PACKAGE_OpenSSL TRUE)
    set(ENV{PKG_CONFIG_PATH} "")
    set(ENV{PKG_CONFIG_LIBDIR} "/usr/lib/pkgconfig:/usr/share/pkgconfig")
endif()
