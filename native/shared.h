/* What the code added to libsekiro.so and libsnperf.so share: a few numbers at a fixed place in
 * libsekiro.so (pacing.ld). */
#include <stdint.h>

#define SHARED_AT 0x12361000u

typedef struct {
    int32_t main_thread;                    /* 0 until the game runs */
    uint32_t frames;                        /* shown so far */
    struct {
        uint32_t waits, sleeps, signals, wakes, contended;
    } main;                                 /* what the main thread did in native/sync.c */
    int32_t pools_to_trim;                  /* for native/pools.c: this many give memory back */
    uint64_t fast_cores, all_cores;         /* bits; 0 on phones with one or two fast cores */
    uint64_t shown_at;                      /* when the last frame was handed over, ns */
    /* Threads the main thread wants woken, for the helper in native/perf, on lines of their own */
    __attribute__((aligned(64))) uint32_t pushed;       /* so many so far */
    int32_t helper;                                     /* NO_HELPER to HELPER_ASLEEP */
    __attribute__((aligned(64))) uint32_t woken;        /* the helper is this far */
    __attribute__((aligned(64))) int *to_wake[16];
} Shared;
enum { NO_HELPER, HELPER_AWAKE, HELPER_ASLEEP };
