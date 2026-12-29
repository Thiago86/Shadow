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
} Shared;
