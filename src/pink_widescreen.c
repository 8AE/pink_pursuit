/* Title-side widescreen activation. The pinned runtime keeps display aspect
 * mod-owned and starts every session at 4:3. This hook reads PINK_ASPECT after
 * launcher/settings resolution and asks the runtime for a native-wide view. */

#include "pink_aspect.h"
#include "mod_plugins.h"

#include <stdio.h>
#include <stdlib.h>

void pink_apply_display_aspect(void) {
    const char *text = getenv("PINK_ASPECT");
    int mode = PINK_ASPECT_CLASSIC;
    int num = 4, den = 3;

    if (!text || !text[0]) return;
    if (pink_aspect_parse(text, &mode) != 0) {
        fprintf(stderr, "Pink Pursuit: ignoring PINK_ASPECT='%s' (use 4:3, 16:9 or auto)\n",
                text);
        return;
    }
    pink_aspect_ratio(mode, &num, &den);
    if (!psx_mod_set_fixed_display_aspect((unsigned)num, (unsigned)den)) {
        fprintf(stderr, "Pink Pursuit: could not select display aspect %d:%d\n", num, den);
        return;
    }
    if (mode == PINK_ASPECT_AUTO)
        (void)psx_mod_set_adaptive_display_aspect(16u, 9u);
    fprintf(stdout, "Pink Pursuit: display aspect %s (%d:%d)\n", text, num, den);
    fflush(stdout);
}
