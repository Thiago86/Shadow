/*
 * libsnperf.so: finds out what the game's threads spend their processor time on, for the log
 * (see PerfLog.java). It says what to make faster next on a phone nobody can attach a profiler
 * to. It also sets which cores the threads may use, so PerfLog can try what is faster.
 *
 * While it watches, the kernel interrupts each chosen thread every 4 ms of processor time (not of
 * waiting time), and a signal handler notes where the thread was. If that is in one of Android's
 * libraries, it also notes which of the game's functions called there. Nothing else happens in
 * the handler. The counting is done afterwards by the thread that asked.
 */
#include "../shared.h"

typedef void *const *const *Env;                    /* JNIEnv: a pointer to a table of functions */
typedef struct { const char *file; void *base; const char *symbol; void *address; } DlInfo;

extern long syscall(long number, ...);
extern int sigaction(int number, const void *action, void *old);
extern int sched_setaffinity(int thread, unsigned long size, const void *cores);
extern int dladdr(const void *address, DlInfo *info);
extern int snprintf(char *to, unsigned long size, const char *format, ...);
extern const char *strrchr(const char *text, int c);
extern int __android_log_write(int priority, const char *tag, const char *text);
extern int open(const char *path, int flags);
extern long read(int file, void *to, unsigned long size);
extern int close(int file);
extern int getpid(void);
extern const char *strstr(const char *text, const char *part);
#include "../arm.h"
#include "helper.h"

#define SIGPROF 27
#ifndef SYS_TIMER_CREATE                            /* 64-bit ARM */
#define SYS_TIMER_CREATE 107
#define SYS_TIMER_SETTIME 110
#define SYS_TIMER_DELETE 111
#endif
#define SIGEV_THREAD_ID 4
#define SA_SIGINFO 4
#define SA_RESTART 0x10000000

#define SAMPLES 32768
#define TIMERS 64
#define GROUPS 4

/* libsekiro.so */
#define CODE_END 0x11b3f030u                        /* its read-only and code part */
#define FUNCTIONS 0x1480494u                        /* .eh_frame_hdr: every function, sorted */
#define OTHER_CORES 0x1235d838u                     /* sn_other_cores, for threads that start later */
#define RENDER_CORES 0x1235d8b8u

static struct { uint64_t at, caller; uint32_t group; } samples[SAMPLES];
static volatile uint32_t count;
static int timers[TIMERS], timer_count;
static uint64_t game;                               /* where libsekiro.so is loaded */

/* bionic's struct sigaction and the kernel's struct sigevent on 64-bit ARM */
struct Action { int flags; void (*handler)(int, const char *, const char *); uint64_t mask; void *restorer; };
struct Event { uint64_t value; int signal, notify, thread, unused[11]; };

#ifndef REGISTER                                    /* x0 to x30, sp and pc in the ucontext */
#define REGISTER(context, n) (*(const uint64_t *)((context) + 184 + 8 * (n)))
#endif
#ifndef SYS_PROCESS_VM_READV
#define SYS_PROCESS_VM_READV 270
/* A system call that leaves errno alone, which the interrupted code may be about to read. */
static inline long quiet_syscall(long number, long a, const void *b, long c, const void *d, long e, long f)
{
    register long x8 __asm__("x8") = number, x0 __asm__("x0") = a, x2 __asm__("x2") = c, x4 __asm__("x4") = e;
    register const void *x1 __asm__("x1") = b, *x3 __asm__("x3") = d;
    register long x5 __asm__("x5") = f;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2), "r"(x3), "r"(x4), "r"(x5) : "memory", "cc");
    return x0;
}
#endif
static long process;                                /* its id */

/* Reads two words that may not exist: x29 can hold anything. */
static int peek(uint64_t at, uint64_t *pair)
{
    struct { const void *start; uint64_t size; } to = {pair, 16}, from = {(const void *)at, 16};
    return quiet_syscall(SYS_PROCESS_VM_READV, process, &to, 1, &from, 1, 0) == 16;
}

/* The return address into the game for a sample in one of Android's libraries, 0 if unknown.
 * Those keep x29 pointing to the last pair of saved x29 and return address. */
static uint64_t caller(const char *context)
{
    uint64_t sp = REGISTER(context, 31), frame = REGISTER(context, 29);
    uint64_t address = sp >> 39 ? 0xffffffffffff : 0x7fffffffff;    /* above it newer cores sign */
    uint64_t back = REGISTER(context, 30) & address;
    if (back - game < CODE_END) return back;
    for (int i = 0; i < 24 && frame - sp < 65536 && !(frame & 7); i++) {
        uint64_t pair[2];
        if (!peek(frame, pair)) break;
        back = pair[1] & address;
        if (back - game < CODE_END) return back;
        if (pair[0] <= frame) break;
        frame = pair[0];
    }
    return 0;
}

/* The event's value is at 24 in the siginfo. */
static void sample(int number, const char *info, const char *context)
{
    (void)number;
    uint32_t i = __atomic_fetch_add(&count, 1, __ATOMIC_RELAXED);
    if (i >= SAMPLES) return;
    uint64_t at = REGISTER(context, 32);
    samples[i].at = at;
    samples[i].caller = at - game < CODE_END ? 0 : caller(context);
    samples[i].group = *(const uint32_t *)(info + 24);
}

/* Calls each(line) for the lines of a file in /proc/self. */
static void lines_of(const char *path, void (*each)(const char *))
{
    static char text[16384];
    static char line[512];
    unsigned length = 0;
    int file = open(path, 0);
    if (file < 0) return;
    for (long got; (got = read(file, text, sizeof text)) > 0;) {
        for (long i = 0; i < got; i++) {
            if (text[i] != '\n') {
                if (length < sizeof line - 1) line[length++] = text[i];
                continue;
            }
            line[length] = 0;
            length = 0;
            each(line);
        }
    }
    close(file);
}

static uint64_t hex(const char **text)
{
    uint64_t value = 0;
    for (; **text > ' ' && **text != '-'; ++*text) value = value << 4 | (**text <= '9' ? **text - '0' : **text - 'a' + 10);
    return value;
}

static void game_line(const char *line)
{
    if (!game && strstr(line, "/libsekiro.so")) game = hex(&line);
}

static volatile Shared *shared(void)
{
    if (!game) lines_of("/proc/self/maps", game_line);
    return game ? (volatile Shared *)(game + SHARED_AT) : 0;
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

/* What a sample counts for: a function of the game, or a library (libc: one of its functions)
 * and the function of the game that called it, "libc.so:memcpy<9e7cb14". */
static uint64_t place(uint64_t address, uint64_t from, char *name, unsigned long size)
{
    if (address - game < CODE_END) {
        uint32_t start = function_at(address - game);
        if (name) snprintf(name, size, "%x", start);
        return start;
    }
    DlInfo info;
    uint64_t key = 1;
    uint32_t start = from ? function_at(from - game) : 0;
    const char *file = "?";
    int named = 0;
    if (dladdr((const void *)address, &info) && info.file) {
        file = strrchr(info.file, '/');
        file = file ? file + 1 : info.file;
        named = strstr(file, "libc.so") != 0 && info.symbol;
        key = named ? (uint64_t)info.address : (uint64_t)info.base;
    }
    if (name) {
        int length = snprintf(name, size, named ? "%s:%s" : "%s", file, info.symbol);
        if (from && length > 0 && (unsigned long)length < size) snprintf(name + length, size - length, "<%x", start);
    }
    return key * 0x100000001b3ull ^ (uint64_t)start << 32;
}

static void report(uint32_t group, long all, const char *title, int lines)
{
    static struct { uint64_t key; uint32_t example, hits; } found[4096];
    static char text[1000];
    long places = 0, n = 0;
    for (long i = 0; i < all; i++) {
        if (samples[i].group != group) continue;
        n++;
        uint64_t key = place(samples[i].at, samples[i].caller, 0, 0);
        long j = (long)(key * 0x9e3779b97f4a7c15ull >> 52), tries = 0;
        while (found[j].hits && found[j].key != key && ++tries < 4096) j = (j + 1) & 4095;
        if (tries >= 4096) continue;
        if (!found[j].hits++) places++;
        found[j].key = key;
        found[j].example = i;
    }
    int length = snprintf(text, sizeof text, "profile: %s, %ld samples in %ld places:", title, n, places);
    for (int shown = 0; n > 50 && shown < lines; shown++) {
        long best = 0;
        for (long j = 1; j < 4096; j++)
            if (found[j].hits > found[best].hits) best = j;
        if (found[best].hits < 2) break;
        char name[96];
        place(samples[found[best].example].at, samples[found[best].example].caller, name, sizeof name);
        if (length > (int)sizeof text - 140) {
            __android_log_write(4, "SekiroNative", text);
            length = snprintf(text, sizeof text, "profile:  ");
        }
        uint32_t share = found[best].hits * 1000u / (uint32_t)n;
        length += snprintf(text + length, sizeof text - length, " %s %u.%u", name, share / 10, share % 10);
        found[best].hits = 0;
    }
    if (n > 50) __android_log_write(4, "SekiroNative", text);
    for (long j = 0; j < 4096; j++) found[j].hits = 0;
}

/* Java's thread "Waker" stays in here. */
void Java_com_sekironative_port_Cores_wakeForMain(Env env, void *self)
{
    (void)env, (void)self;
    if (shared()) wake_for_main(shared());
}

/* The game's main thread, 0 until it runs. */
int Java_com_sekironative_port_PerfLog_mainThread(Env env, void *self)
{
    (void)env, (void)self;
    volatile Shared *s = shared();
    return s ? s->main_thread : 0;
}

/* Frames in 1000 s, from the last frame before the previous call to the last one before this. */
int Java_com_sekironative_port_Cores_rate(Env env, void *self)
{
    static uint32_t frames;
    static uint64_t at;
    (void)env, (void)self;
    volatile Shared *s = shared();
    if (!s) return 0;
    uint32_t now;
    uint64_t shown;
    do {
        now = s->frames;
        shown = s->shown_at;
    } while (now != s->frames);
    int rate = shown > at ? (int)((uint64_t)(now - frames) * 1000000000000ull / (shown - at)) : 0;
    frames = now;
    at = shown;
    return rate;
}

/* The fast cores or all cores, as bits; 0 if this phone's threads stay where they are. */
int64_t Java_com_sekironative_port_Cores_which(Env env, void *self, uint8_t all)
{
    (void)env, (void)self;
    volatile Shared *s = shared();
    return !s ? 0 : all ? s->all_cores : s->fast_cores;
}

static int numbers(Env env, void *array, int *to, int most)
{
    int n = ((int (*)(Env, void *))(*env)[171])(env, array);            /* GetArrayLength */
    if (n > most) n = most;
    ((void (*)(Env, void *, int, int, int *))(*env)[203])(env, array, 0, n, to);    /* GetIntArrayRegion */
    return n;
}

/* The cores these threads may use from now on. */
void Java_com_sekironative_port_Cores_place(Env env, void *self, void *threads, int64_t cores)
{
    (void)self;
    int ids[512], n = numbers(env, threads, ids, 512);
    for (int i = 0; i < n; i++) sched_setaffinity(ids[i], sizeof cores, &cores);
}

/* The same for threads that start later. */
void Java_com_sekironative_port_Cores_placeLater(Env env, void *self, int64_t render, int64_t others)
{
    (void)env, (void)self;
    if (!shared()) return;
    *(volatile int64_t *)(game + RENDER_CORES) = render;
    *(volatile int64_t *)(game + OTHER_CORES) = others;
}

static long gpu_maps, gpu_bytes, all_maps;
static void map_line(const char *line)
{
    all_maps++;
    if (!strstr(line, "kgsl")) return;
    uint64_t start = hex(&line);
    line++;
    gpu_maps++;
    gpu_bytes += hex(&line) - start;
}

/* What the main thread did in a frame since the last call, and the driver's memory. */
void Java_com_sekironative_port_PerfLog_counts(Env env, void *self, int seconds)
{
    static Shared last;
    static int calls;
    char text[400];
    (void)env, (void)self;
    volatile Shared *s = shared();
    Shared now = {.frames = s->frames, .main = {s->main.waits, s->main.sleeps, s->main.signals, s->main.wakes, s->main.contended}};
    uint32_t frames = now.frames - last.frames;
    if (!frames) return;
#define A_FRAME(what) (now.main.what - last.main.what) / frames
    if (calls++ % 3 == 0) {                         /* reading the list takes a while */
        gpu_maps = gpu_bytes = all_maps = 0;
        lines_of("/proc/self/maps", map_line);
    }
    if (gpu_maps > 24000) s->pools_to_trim = 60;
    snprintf(text, sizeof text, "perf: %u.%u frames/s | main thread in a frame: %u waits (%u asleep), %u signals (%u wake "
             "another), %u locks in use | GPU memory in view: %ld MB in %ld pieces, %ld maps in all", frames / seconds,
             frames * 10 / seconds % 10, A_FRAME(waits), A_FRAME(sleeps), A_FRAME(signals), A_FRAME(wakes),
             A_FRAME(contended), gpu_bytes >> 20, gpu_maps, all_maps);
    __android_log_write(4, "SekiroNative", text);
    last = now;
}

/* Watches the threads until report(). Each has a group: 0 to 3. */
void Java_com_sekironative_port_PerfLog_watch(Env env, void *self, void *threads, void *groups)
{
    (void)self;
    int ids[TIMERS], kinds[TIMERS];
    int n = numbers(env, threads, ids, TIMERS);
    numbers(env, groups, kinds, TIMERS);
    if (!shared()) return;
    process = getpid();
    struct Action action = {SA_SIGINFO | SA_RESTART, sample, 0, 0};
    if (sigaction(SIGPROF, &action, 0)) return;
    count = 0;
    timer_count = 0;
    for (int i = 0; i < n; i++) {
        struct Event event = {(uint64_t)kinds[i], SIGPROF, SIGEV_THREAD_ID, ids[i], {0}};
        long period[4] = {0, 4000000, 0, 4000000};                      /* interval and first, 4 ms */
        long clock = (int)(~(unsigned)ids[i] << 3 | 6);                 /* that thread's own time */
        int timer;
        if (syscall(SYS_TIMER_CREATE, clock, &event, &timer)) continue;
        syscall(SYS_TIMER_SETTIME, (long)timer, 0l, period, 0l);
        timers[timer_count++] = timer;
    }
}

void Java_com_sekironative_port_PerfLog_report(Env env, void *self)
{
    static const char *const titles[GROUPS] = {"main thread", "drawing threads", "sound", "other threads"};
    static const int lines[GROUPS] = {90, 80, 14, 40};
    (void)env, (void)self;
    for (int i = 0; i < timer_count; i++) syscall(SYS_TIMER_DELETE, (long)timers[i]);
    timer_count = 0;
    long n = count < SAMPLES ? count : SAMPLES;
    for (int group = 0; group < GROUPS; group++) report(group, n, titles[group], lines[group]);
}
