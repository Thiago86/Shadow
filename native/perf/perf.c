/*
 * libsnperf.so: finds out which functions the game's threads spend their processor time in, for
 * the log (see PerfLog.java). It says what to make faster next on a phone nobody can attach a
 * profiler to.
 *
 * While it runs, the kernel interrupts each chosen thread every 4 ms of processor time (not of
 * waiting time), and a signal handler notes where the thread was. Nothing else happens in the
 * handler. The counting is done afterwards by the thread that asked.
 */
#include <stdint.h>

typedef void *const *const *Env;                    /* JNIEnv: a pointer to a table of functions */
typedef struct { const char *file; void *base; const char *symbol; void *address; } DlInfo;

extern long syscall(long number, ...);
extern int sigaction(int number, const void *action, void *old);
extern int dladdr(const void *address, DlInfo *info);
extern int snprintf(char *to, unsigned long size, const char *format, ...);
extern const char *strrchr(const char *text, int c);
extern int __android_log_write(int priority, const char *tag, const char *text);
extern int open(const char *path, int flags);
extern long read(int file, void *to, unsigned long size);
extern int close(int file);
extern const char *strstr(const char *text, const char *part);

#define SIGPROF 27
#ifndef SYS_TIMER_CREATE                            /* 64-bit ARM */
#define SYS_TIMER_CREATE 107
#define SYS_TIMER_SETTIME 110
#define SYS_TIMER_DELETE 111
#endif
#define SIGEV_THREAD_ID 4
#define SA_SIGINFO 4
#define SA_RESTART 0x10000000

#define SAMPLES 65536
#define TIMERS 64
#define GROUPS 4

/* libsekiro.so */
#define CODE_END 0x11b3f030u                        /* its read-only and code part */
#define FUNCTIONS 0x1480494u                        /* .eh_frame_hdr: every function, sorted */
#define MAIN_THREAD 0x12361000u                     /* native/boost.c notes the thread there */

static uint64_t samples[SAMPLES];                   /* group in the top byte, then the address */
static volatile uint32_t count;
static int timers[TIMERS], timer_count;
static uint64_t game;                               /* where libsekiro.so is loaded */

/* bionic's struct sigaction and the kernel's struct sigevent on 64-bit ARM */
struct Action { int flags; void (*handler)(int, const char *, const char *); uint64_t mask; void *restorer; };
struct Event { uint64_t value; int signal, notify, thread, unused[11]; };

#ifndef PC_AT
#define PC_AT 440                                   /* the program counter in the ucontext */
#endif

/* The event's value is at 24 in the siginfo. */
static void sample(int number, const char *info, const char *context)
{
    (void)number;
    uint32_t at = __atomic_fetch_add(&count, 1, __ATOMIC_RELAXED);
    if (at < SAMPLES)
        samples[at] = (uint64_t)*(const uint32_t *)(info + 24) << 56 | *(const uint64_t *)(context + PC_AT);
}

static void find_game(void)
{
    static char text[4096];
    char line[512];
    unsigned length = 0;
    int file = open("/proc/self/maps", 0);
    if (file < 0) return;
    long got;
    while (!game && (got = read(file, text, sizeof text)) > 0) {
        for (long i = 0; i < got && !game; i++) {
            if (text[i] != '\n') {
                if (length < sizeof line - 1) line[length++] = text[i];
                continue;
            }
            line[length] = 0;
            length = 0;
            if (!strstr(line, "/libsekiro.so")) continue;
            for (const char *c = line; *c != '-'; c++)
                game = game << 4 | (*c <= '9' ? *c - '0' : *c - 'a' + 10);
        }
    }
    close(file);
}

/* The start of the function an address in libsekiro.so belongs to. */
static uint32_t function_at(uint32_t address)
{
    const int32_t *table = (const int32_t *)(game + FUNCTIONS + 12);
    uint32_t low = 0, high = *(const uint32_t *)(game + FUNCTIONS + 8);
    while (high - low > 1) {
        uint32_t middle = (low + high) / 2;
        if (FUNCTIONS + (uint32_t)table[2 * middle] <= address) low = middle;
        else high = middle;
    }
    return FUNCTIONS + table[2 * low];
}

static void sort(uint64_t *v, long n)               /* heap sort: no recursion, no extra memory */
{
    for (long start = n / 2 - 1, end = n; end > 1;) {
        if (start >= 0) {
            start--;
        } else {
            uint64_t last = v[--end];
            v[end] = v[0];
            v[0] = last;
        }
        for (long root = start + 1, child; (child = 2 * root + 1) < end; root = child) {
            if (child + 1 < end && v[child] < v[child + 1]) child++;
            if (v[root] >= v[child]) break;
            uint64_t swap = v[root];
            v[root] = v[child];
            v[child] = swap;
        }
    }
}

/* What a sample counts for: a function of the game, or a library (libc: one of its functions). */
static uint64_t place(uint64_t address, char *name, unsigned long size)
{
    if (address - game < CODE_END) {
        uint32_t start = function_at(address - game);
        if (name) snprintf(name, size, "%x", start);
        return start;
    }
    DlInfo info;
    if (!dladdr((const void *)address, &info) || !info.file) {
        if (name) snprintf(name, size, "?");
        return 1;
    }
    const char *file = strrchr(info.file, '/');
    file = file ? file + 1 : info.file;
    int libc = strstr(file, "libc.so") != 0 && info.symbol;
    if (name) snprintf(name, size, libc ? "%s:%s" : "%s", file, info.symbol);
    return libc ? (uint64_t)info.address : (uint64_t)info.base;
}

static void report(uint64_t *from, long n, const char *title, int lines)
{
    static struct { uint64_t key, example; uint32_t hits; } found[4096];
    static char text[1000];
    long places = 0;
    for (long i = 0; i < n; i++) {
        uint64_t address = from[i] & 0xffffffffffffff, key = place(address, 0, 0);
        long j = (long)(key * 0x9e3779b97f4a7c15ull >> 52), tries = 0;
        while (found[j].hits && found[j].key != key && ++tries < 4096) j = (j + 1) & 4095;
        if (tries >= 4096) continue;
        if (!found[j].hits++) places++;
        found[j].key = key;
        found[j].example = address;
    }
    int length = snprintf(text, sizeof text, "profile: %s, %ld samples in %ld places:", title, n, places);
    for (int shown = 0; shown < lines; shown++) {
        long best = 0;
        for (long j = 1; j < 4096; j++)
            if (found[j].hits > found[best].hits) best = j;
        if (found[best].hits < 2) break;
        char name[96];
        place(found[best].example, name, sizeof name);
        if (length > (int)sizeof text - 140) {
            __android_log_write(4, "SekiroNative", text);
            length = snprintf(text, sizeof text, "profile:  ");
        }
        uint32_t share = found[best].hits * 1000u / (uint32_t)n;
        length += snprintf(text + length, sizeof text - length, " %s %u.%u", name, share / 10, share % 10);
        found[best].hits = 0;
    }
    __android_log_write(4, "SekiroNative", text);
    for (long j = 0; j < 4096; j++) found[j].hits = 0;
}

/* The game's main thread, 0 until it runs. */
int Java_com_sekironative_port_PerfLog_mainThread(Env env, void *self)
{
    (void)env, (void)self;
    if (!game) find_game();
    return game ? *(volatile int *)(game + MAIN_THREAD) : 0;
}

/* Watches the threads until report(). Each has a group: 0 to 3. */
void Java_com_sekironative_port_PerfLog_watch(Env env, void *self, void *threads, void *groups)
{
    (void)self;
    int ids[TIMERS], kinds[TIMERS];
    int n = ((int (*)(Env, void *))(*env)[171])(env, threads);          /* GetArrayLength */
    void (*copy)(Env, void *, int, int, int *) = (void (*)(Env, void *, int, int, int *))(*env)[203];
    if (n > TIMERS) n = TIMERS;
    copy(env, threads, 0, n, ids);                                      /* GetIntArrayRegion */
    copy(env, groups, 0, n, kinds);
    if (!game) find_game();
    if (!game) return;
    struct Action action = {SA_SIGINFO | SA_RESTART, sample, 0, 0};
    if (sigaction(SIGPROF, &action, 0)) return;
    count = 0;
    timer_count = 0;
    for (int i = 0; i < n; i++) {
        struct Event event = {(uint64_t)kinds[i], SIGPROF, SIGEV_THREAD_ID, ids[i], {0}};
        long period[4] = {0, 4000000, 0, 4000000};                      /* interval and first, 4 ms */
        long clock = (int)(~(unsigned)ids[i] << 3 | 6);                         /* that thread's own time */
        int timer;
        if (syscall(SYS_TIMER_CREATE, clock, &event, &timer)) continue;
        syscall(SYS_TIMER_SETTIME, (long)timer, 0l, period, 0l);
        timers[timer_count++] = timer;
    }
}

void Java_com_sekironative_port_PerfLog_report(Env env, void *self)
{
    static const char *const titles[GROUPS] = {"main thread", "drawing threads", "sound", "other threads"};
    static const int lines[GROUPS] = {60, 60, 14, 30};
    (void)env, (void)self;
    for (int i = 0; i < timer_count; i++) syscall(SYS_TIMER_DELETE, (long)timers[i]);
    timer_count = 0;
    long n = count < SAMPLES ? count : SAMPLES, start = 0;
    sort(samples, n);
    for (int group = 0; group < GROUPS; group++) {
        long end = start;
        while (end < n && (int)(samples[end] >> 56) == group) end++;
        if (end - start > 50) report(samples + start, end - start, titles[group], lines[group]);
        start = end;
    }
}
