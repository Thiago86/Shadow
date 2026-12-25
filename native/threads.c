/*
 * The threads that make each frame (see scripts/pacing.py).
 *
 * - The port only named the presenting thread in its Android performance hint (ADPF).
 *   The job and draw threads it waits for are added, so their cores get the clock too.
 * - Every 600 frames the log says how long these threads ran and waited for a core,
 *   the clock of each core and Android's heat level.
 */
#include <stdint.h>

extern int open(const char *path, int flags);
extern long read(int fd, void *buffer, unsigned long size);
extern int close(int fd);
extern int snprintf(char *out, unsigned long size, const char *format, ...);
extern unsigned long long strtoull(const char *text, char **end, int base);
extern int strncmp(const char *a, const char *b, unsigned long size);
extern int gettid(void);
extern void *dlopen(const char *name, int flags);
extern void *dlsym(void *handle, const char *name);
extern void sn_log(const char *format, ...);
extern void *sn_hint_session;               /* APerformanceHintSession */

#define SLOTS 24                            /* slot 0 is the presenting thread */
#define CORES 8
enum { MAIN, RENDER, LISTS, JOBS, KINDS };

static int tid[SLOTS], kind[SLOTS];
static uint64_t ran[SLOTS], waited[SLOTS];
static int added, covered;
static uint32_t frames, samples, mhz[CORES];
static void *android, *thermal;

/* Reads the first `count` numbers of a small file. */
static int numbers(const char *path, uint64_t *out, int count)
{
    char text[64];
    int fd = open(path, 0 /* O_RDONLY */);
    if (fd < 0) return 0;
    long got = read(fd, text, sizeof text - 1);
    close(fd);
    if (got <= 0) return 0;
    text[got] = 0;
    char *at = text;
    for (int i = 0; i < count; i++) out[i] = strtoull(at, &at, 10);
    return 1;
}

/* Whether the thread in a slot still runs; forgets one that ended. */
__attribute__((noinline)) static int alive(int slot)
{
    char path[64];
    if (!slot || !tid[slot]) return tid[slot] != 0;     /* slot 0 is the caller */
    snprintf(path, sizeof path, "/proc/self/task/%d/comm", tid[slot]);
    int fd = open(path, 0);
    if (fd >= 0) return close(fd), 1;
    tid[slot] = 0;
    return 0;
}

/* Nanoseconds the thread in a slot ran and waited for a core so far. */
static int stats(int slot, uint64_t out[2])
{
    char path[64];
    if (!alive(slot)) return 0;
    snprintf(path, sizeof path, "/proc/self/task/%d/schedstat", tid[slot]);
    return numbers(path, out, 2);
}

/* Called instead of sn_log when the game names one of its threads. */
void thread_named(const char *format, int id, const char *name)
{
    sn_log(format, id, name);
    if (!name) return;
    int k = !strncmp(name, "GXRenderThread", 14) ? RENDER
          : !strncmp(name, "GXWorker", 8) ? LISTS
          : !strncmp(name, "FD4JobWorker", 12) ? JOBS : MAIN;
    if (k == MAIN) return;
    int slot = __atomic_add_fetch(&added, 1, __ATOMIC_RELAXED);
    if (slot >= SLOTS) return;
    kind[slot] = k;
    __atomic_store_n(&tid[slot], id, __ATOMIC_RELEASE);
}

static void *android_call(const char *name)
{
    if (!android) android = dlopen("libandroid.so", 2 /* RTLD_NOW */);
    return android ? dlsym(android, name) : 0;
}

/* Puts every frame thread in the performance hint. */
static void cover(void)
{
    int list[SLOTS], n = 0;
    covered = added;
    for (int i = 0; i < SLOTS; i++)
        if (alive(i)) list[n++] = tid[i];
    int (*set)(void *, const int *, unsigned long) = android_call("APerformanceHint_setThreads");
    int result = set && sn_hint_session ? set(sn_hint_session, list, n) : -1;
    sn_log("adpf: %d frame threads in the hint (result %d)", n, result);
}

static void report(uint32_t over)
{
    float run[KINDS] = {0}, wait[KINDS] = {0}, most[KINDS] = {0};
    int count[KINDS] = {0};
    for (int i = 0; i < SLOTS; i++) {
        uint64_t now[2];
        if (!stats(i, now)) continue;
        int k = kind[i];
        float r = (float)(now[0] - ran[i]) / 1e6f / over;
        wait[k] += (float)(now[1] - waited[i]) / 1e6f / over;
        ran[i] = now[0];
        waited[i] = now[1];
        run[k] += r;
        count[k]++;
        if (r > most[k]) most[k] = r;
    }
    sn_log("threads ms/frame ran+waited: main %.1f+%.1f, render %.1f+%.1f, "
           "%d draw %.1f+%.1f (max %.1f), %d job %.1f+%.1f (max %.1f)",
           run[MAIN], wait[MAIN], run[RENDER], wait[RENDER], count[LISTS], run[LISTS],
           wait[LISTS], most[LISTS], count[JOBS], run[JOBS], wait[JOBS], most[JOBS]);

    int (*heat)(void *) = android_call("AThermal_getCurrentThermalStatus");
    void *(*acquire)(void) = android_call("AThermal_acquireManager");
    if (!thermal && acquire) thermal = acquire();
    uint32_t n = samples ? samples : 1;
    sn_log("cores MHz %u %u %u %u %u %u %u %u, heat level %d",
           mhz[0] / n, mhz[1] / n, mhz[2] / n, mhz[3] / n, mhz[4] / n, mhz[5] / n,
           mhz[6] / n, mhz[7] / n, thermal && heat ? heat(thermal) : -1);
    for (int c = 0; c < CORES; c++) mhz[c] = 0;
    samples = 0;
}

/* Called for every presented frame, on the presenting thread. */
void threads_frame(void)
{
    frames++;
    if (!tid[0]) tid[0] = gettid();
    if (covered != added && !(frames & 63)) cover();
    if (!(frames % 60)) {
        samples++;
        for (int c = 0; c < CORES; c++) {
            char path[64];
            uint64_t khz;
            snprintf(path, sizeof path, "/sys/devices/system/cpu/cpu%d/cpufreq/scaling_cur_freq", c);
            if (numbers(path, &khz, 1)) mhz[c] += khz / 1000;
        }
    }
    if (!(frames % 600)) report(600);
}
