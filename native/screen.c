/*
 * Less work, and so less heat, around the screen (see scripts/pacing.py).
 *
 * - With the app in the background the game went on drawing at full speed, unseen, for as long
 *   as Android let it. Now it waits there, with one frame a second to keep everything alive.
 * - The picture is 1560x720, but it was enlarged to 3120x1440 on the GPU in every frame. The
 *   display hardware does that by itself, so the screen's images are now as large as the picture.
 */
#include <stdint.h>

extern int usleep(unsigned microseconds);
extern void sn_log(const char *format, ...);
extern void *volatile g_native_window;      /* 0 while the app has no window */

typedef struct { uint32_t min_images, max_images, width, height; } SurfaceCapabilities;

/* dxgi::SwapChain */
#define PICTURE_HEIGHT 0x3c
#define VK_SURFACE 0x88

static int away;

/* Called at the start of dxgi::Present, before it takes any lock. The first call without a window
 * goes through, for Present to release the surface. */
void wait_for_window(const char *chain)
{
    if (g_native_window || *(void *const *)(chain + VK_SURFACE)) return;
    if (!away) sn_log("background: the game waits");
    away = 1;
    for (int i = 0; i < 50 && !g_native_window; i++) usleep(20000);
    if (!g_native_window) return;
    sn_log("background: back on screen");
    away = 0;
}

/* In place of vkGetPhysicalDeviceSurfaceCapabilitiesKHR in create_vk_swapchain, which makes the
 * images as large as the "current extent". At least 720 lines, for the touch buttons' sake. */
int surface_capabilities(void *physical, uint64_t surface, SurfaceCapabilities *out,
                         int (*get)(void *, uint64_t, SurfaceCapabilities *), const char *chain)
{
    int result = get(physical, surface, out);
    uint32_t lines = *(const uint32_t *)(chain + PICTURE_HEIGHT);
    if (lines < 720) lines = 720;
    if (!result && out->width != 0xffffffff && lines < out->height) {
        out->width = out->width * lines / out->height;
        out->height = lines;
    }
    return result;
}
