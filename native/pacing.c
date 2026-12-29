/*
 * Frame pacing added to libsekiro.so (see scripts/pacing.py).
 *
 * - Each frame asks Android to show it an exact frame time after the one before
 *   (VkPresentTimesInfoGOOGLE), instead of whenever it happens to be ready.
 * - The times the frames really reached the screen are logged every 600 frames.
 * - A new FRAME-RATE LIMIT from the menu applies at once.
 * - The limit is the most the game aims for: while the phone can't hold it, the game runs at an
 *   even 60 or 30 instead of going flat out, which only heats the phone until it slows down.
 */
#include "shared.h"

typedef struct { long sec, nsec; } Time;
extern int clock_gettime(int clock, Time *time);
extern void *dlsym(void *handle, const char *name);
extern void sn_log(const char *format, ...);
extern int64_t frame_sleep(void);           /* ns this thread slept in the frame limiter so far */

extern Shared shared;                       /* boost.c */

/* variables of libsekiro.so, placed by pacing.ld */
extern float sn_fps_target;                 /* seconds per frame, 0 until the limiter ran */
extern volatile uint8_t sn_fps_target_guard;
extern int sn_fps_cap_applied;              /* the menu says "restart" while it differs */
extern void *sn_hint_session;               /* APerformanceHintSession */
extern void *(*p_vkGetDeviceProcAddr)(void *device, const char *name);

typedef struct {
    int32_t sType; const void *pNext; uint32_t flags, queueCreateInfoCount;
    const void *pQueueCreateInfos; uint32_t enabledLayerCount;
    const char *const *ppEnabledLayerNames; uint32_t enabledExtensionCount;
    const char *const *ppEnabledExtensionNames; const void *pEnabledFeatures;
} DeviceCreateInfo;

typedef struct {
    int32_t sType; const void *pNext; uint32_t waitSemaphoreCount; const void *pWaitSemaphores;
    uint32_t swapchainCount; const uint64_t *pSwapchains; const uint32_t *pImageIndices;
    int32_t *pResults;
} PresentInfo;

typedef struct { uint32_t presentID; uint64_t desired; } PresentTime;
typedef struct { int32_t sType; const void *pNext; uint32_t count; const PresentTime *pTimes; } PresentTimesInfo;
typedef struct { uint32_t presentID; uint64_t desired, actual, earliest, margin; } PastTiming;

#define PRESENT_TIMES_INFO_GOOGLE 1000092000
#define AS_SOON_AS_READY 0x8000000000000000ull  /* NATIVE_WINDOW_TIMESTAMP_AUTO */

static const char *extensions[64];
static void *device;
static int (*past_timing)(void *, uint64_t, uint32_t *, PastTiming *);

static PresentTime present_time;
static PresentTimesInfo times_info;
static uint64_t next_slot, last_present, last_shown;
static int64_t average, busy, slept;        /* ns a frame: interval, and interval - sleep */
static uint32_t present_id, last_shown_id, shown[6], shown_count, missed, hint_ns;

static int wanted, holding;                 /* the menu's limit, and the one in force */
static uint32_t slow, easy, patience, since;

/* The value the limiter hook in entry.S last wrote, so a later limit can replace it. */
uint32_t limiter_written;

int create_device(void *physical, const DeviceCreateInfo *info, const void *allocator, void **out,
                  int (*create)(void *, const DeviceCreateInfo *, const void *, void **))
{
    uint32_t count = info->enabledExtensionCount;
    if (count < 63) {
        DeviceCreateInfo with = *info;
        for (uint32_t i = 0; i < count; i++) extensions[i] = info->ppEnabledExtensionNames[i];
        extensions[count] = "VK_GOOGLE_display_timing";
        with.enabledExtensionCount = count + 1;
        with.ppEnabledExtensionNames = extensions;
        int result = create(physical, &with, allocator, out);
        if (result == 0) {
            device = *out;
            past_timing = p_vkGetDeviceProcAddr(device, "vkGetPastPresentationTimingGOOGLE");
            sn_log("pacing: display timing %s", past_timing ? "on" : "without feedback");
            return 0;
        }
        sn_log("pacing: VK_GOOGLE_display_timing refused (%d)", result);
    }
    return create(physical, info, allocator, out);
}

static uint64_t now_ns(void)
{
    Time time;
    clock_gettime(1 /* CLOCK_MONOTONIC */, &time);
    return (uint64_t)time.sec * 1000000000u + time.nsec;
}

#define PATIENCE 120                        /* easy frames before a higher limit is tried */

static void aim(int cap)
{
    holding = cap;
    sn_fps_target = 1.0f / cap;
    hint_ns = 850000000u / cap;             /* Android's CPU scheduler: finish in 85% of it */
    slow = easy = since = 0;
}

/* Lowers the limit in force when the phone can't hold it, raises it when there is time to spare.
 * Going up is a guess, so each failed try makes the next one wait longer. */
static void adapt(uint64_t passed)
{
    int64_t sleep = frame_sleep(), work = (int64_t)passed - (sleep - slept);
    slept = sleep;
    if (!(sn_fps_target > 0)) return;       /* the limiter has not run yet */
    if (!wanted) {
        wanted = holding = (int)(1.0f / sn_fps_target + 0.5f);
        patience = PATIENCE;
    }
    if (passed > 250000000u) {              /* a load or a pause says nothing */
        slow = easy = 0;
        return;
    }
    busy += (work - busy) / 32;
    if (++since == 3600 && holding == wanted) patience = PATIENCE;
    int64_t period = 1000000000 / holding;
    int up = holding < 60 && wanted > 60 ? 60 : wanted;
    slow = holding > 30 && average > period * 5 / 4 ? slow + 1 : 0;
    easy = holding < wanted && busy < 750000000 / up ? easy + 1 : 0;
    if (slow >= 45) {
        int down = holding > 60 ? 60 : 30;
        sn_log("pacing: %d FPS not held (%d ms a frame), now an even %d", holding,
               (int)(average / 1000000), down);
        if (since < 1200) patience = patience < 900 ? patience * 4 : 3600;
        aim(down);
    } else if (easy >= patience) {
        sn_log("pacing: %d ms of work a frame, trying %d FPS", (int)(busy / 1000000), up);
        aim(up);
    }
}

/* When the frame being presented should appear on screen. */
static uint64_t slot(void)
{
    uint64_t now = now_ns(), passed = now - last_present;
    last_present = now;
    if (passed > 500000000u)                /* first frame, or back from a pause */
        average = sn_fps_target > 0 ? (int64_t)(sn_fps_target * 1e9f) : 0;
    else
        average += ((int64_t)passed - average) / 16;
    adapt(passed);
    uint64_t period = sn_fps_target > 0 ? (uint64_t)(sn_fps_target * 1e9f) : 0;
    if (!period || average > (int64_t)(period + period / 5)) {
        next_slot = 0;                      /* the phone can't keep up: hold nothing back */
        return AS_SOON_AS_READY;
    }
    uint64_t lead = period * 17 / 20;       /* time the GPU gets to finish the frame */
    uint64_t at = next_slot + period;
    if (at < now + lead)
        at = now + lead;                    /* late: start a new cadence from here */
    else if (at > now + lead + period / 2)
        at = now + lead + period / 2;       /* don't let the delay grow */
    return next_slot = at;
}

/* Counts the time between frames as the screen really showed them. */
static void count_shown(uint64_t swapchain)
{
    PastTiming past[8];
    uint32_t count = 8;
    if (!past_timing || past_timing(device, swapchain, &count, past) < 0) return;
    for (uint32_t i = 0; i < count; i++) {
        uint64_t actual = past[i].actual, asked = past[i].desired;
        if ((int64_t)actual <= 0) continue;                 /* dropped: never shown */
        if (last_shown && past[i].presentID - last_shown_id < 8) {
            uint64_t ms = (actual - last_shown) / 1000000u;
            shown[ms < 21 ? 0 : ms < 29 ? 1 : ms < 37 ? 2 : ms < 46 ? 3 : ms < 55 ? 4 : 5]++;
            shown_count++;
            if ((int64_t)asked > 0 && actual > asked + 10000000u) missed++;
        }
        last_shown_id = past[i].presentID;
        last_shown = actual;
    }
    if (shown_count >= 600) {
        sn_log("pacing: on screen ms <21 %u | 21-29 %u | 29-37 %u | 37-46 %u | 46-55 %u | >55 %u; "
               "%u over 10 ms late", shown[0], shown[1], shown[2], shown[3], shown[4],
               shown[5], missed);
        for (int i = 0; i < 6; i++) shown[i] = 0;
        shown_count = missed = 0;
    }
}

int present(void *queue, PresentInfo *info, int (*call)(void *, const PresentInfo *))
{
    const void *next = info->pNext;
    int single = info->swapchainCount == 1;
    if (single) {
        present_time.presentID = ++present_id;
        present_time.desired = slot();
        times_info.sType = PRESENT_TIMES_INFO_GOOGLE;
        times_info.pNext = next;
        times_info.count = 1;
        times_info.pTimes = &present_time;
        info->pNext = &times_info;
        shared.shown_at = last_present;
        shared.frames++;
    }
    int result = call(queue, info);
    info->pNext = next;
    if (single) count_shown(info->pSwapchains[0]);
    if (hint_ns) {                          /* a new limit: tell Android's CPU scheduler too */
        int (*update)(void *, int64_t) = dlsym(0, "APerformanceHint_updateTargetWorkDuration");
        if (update && sn_hint_session) update(sn_hint_session, hint_ns);
        hint_ns = 0;
    }
    return result;
}

/* Called instead of sn_log when the menu has saved a new FRAME-RATE LIMIT. */
void cap_changed(const char *format, int cap)
{
    if (!(sn_fps_target_guard & 1)) {       /* the limiter has not read the file yet */
        sn_log(format, cap);
        return;
    }
    if (cap < 30) cap = 30;                 /* the limits sn_fps_limit applies */
    if (cap > 240) cap = 240;
    sn_fps_cap_applied = wanted = cap;
    patience = PATIENCE;
    aim(cap);
    sn_log("touch: frame-rate limit %d (applied now)", cap);
}
