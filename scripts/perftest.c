/*
 * Checks native/perf/perf.c on a PC: the counting of samples, who called into a library, the
 * frame rate and the cores.
 *
 *     gcc -O1 -fno-omit-frame-pointer -shared -fPIC -DLIBRARY scripts/perftest.c -o /tmp/libbusy.so
 *     gcc -O1 -fno-omit-frame-pointer -w scripts/perftest.c -o /tmp/perftest -pthread -ldl
 *     /tmp/perftest /tmp/libbusy.so <libsekiro.so>
 *
 * or as ARM64 code with aarch64-linux-gnu-gcc and qemu-aarch64 -L /usr/aarch64-linux-gnu.
 */
#ifdef LIBRARY
double library_work(double x, long n)
{
    for (long i = 0; i < n; i++) x = x * 1.0000001 + 1e-9;
    return x;
}
#else
#define _GNU_SOURCE
#include <dlfcn.h>
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <time.h>
#include <ucontext.h>
#include <unistd.h>

#ifdef __x86_64__
#define SYS_TIMER_CREATE 222
#define SYS_TIMER_SETTIME 223
#define SYS_TIMER_DELETE 226
#define SYS_PROCESS_VM_READV 310
#define quiet_syscall syscall
static uint64_t registers(const char *context, int n)
{
    const greg_t *r = ((const ucontext_t *)context)->uc_mcontext.gregs;
    /* library_work() has no frame, so what x30 holds on ARM is on top of the stack here */
    return n == 29 ? r[REG_RBP] : n == 30 ? *(uint64_t *)r[REG_RSP] : n == 31 ? r[REG_RSP] : n == 32 ? r[REG_RIP] : 0;
}
#define REGISTER(context, n) registers(context, n)
#endif

static int android_sigaction(int number, const void *action, void *old);
static int note(int priority, const char *tag, const char *text);
#define sigaction(a, b, c) android_sigaction(a, b, c)
#define sched_setaffinity(a, b, c) set_cores(a, b, c)
#define __android_log_write note
#undef SIGPROF
#undef SIGEV_THREAD_ID
#undef SA_SIGINFO
#undef SA_RESTART
#undef CODE_END
static int set_cores(int thread, unsigned long size, const void *cores);
/* the declarations in perf.c are for Android's libc */
#define DlInfo Android_info
#define dladdr(address, info) android_dladdr(address, info)
#define syscall android_syscall
#define open(path, flags) android_open(path, flags)
#define strrchr android_strrchr
#define strstr android_strstr
#define snprintf android_snprintf
#define read android_read
#define close android_close
#include "../native/perf/perf.c"
#undef sigaction
#undef sched_setaffinity
#undef dladdr
#undef syscall
#undef open
#undef strrchr
#undef strstr
#undef snprintf
#undef read
#undef close
long android_syscall(long n, ...) { long *a = (long *)&n; (void)a; __builtin_va_list l; __builtin_va_start(l, n);
    long x[4]; for (int i = 0; i < 4; i++) x[i] = __builtin_va_arg(l, long); __builtin_va_end(l); return syscall(n, x[0], x[1], x[2], x[3]); }
int android_dladdr(const void *a, Android_info *i) { return dladdr(a, (Dl_info *)i); }
int android_open(const char *p, int f) { return (open)(p, f); }
const char *android_strrchr(const char *t, int c) { return (strrchr)(t, c); }
const char *android_strstr(const char *t, const char *p) { return (strstr)(t, p); }
int android_snprintf(char *to, unsigned long n, const char *f, ...) { __builtin_va_list l; __builtin_va_start(l, f);
    int r = vsnprintf(to, n, f, l); __builtin_va_end(l); return r; }
long android_read(int f, void *to, unsigned long n) { return (read)(f, to, n); }
int android_close(int f) { return (close)(f); }
static int android_sigaction(int number, const void *action, void *old)
{
    const struct Action *a = action;
    struct sigaction real = {.sa_flags = a->flags, .sa_sigaction = (void *)a->handler};
    return sigaction(number, &real, 0);
}
static int set_cores(int thread, unsigned long size, const void *cores)
{
    return syscall(SYS_sched_setaffinity, (long)thread, size, cores);
}

static char noted[200000];
static int note(int priority, const char *tag, const char *text)
{
    strcat(strcat(noted, text), "\n");
    return 0;
}

static int bad;
static void check(const char *name, int ok)
{
    printf("%s %s\n", ok ? "ok    " : "FAILED", name);
    bad |= !ok;
}

static int length_of(Env env, void *array) { return *(int *)array; }
static void part_of(Env env, void *array, int start, int n, int *to) { memcpy(to, (int *)array + 1 + start, 4 * n); }

static double (*library_work)(double, long);
static volatile int over;
static volatile double sink;
__attribute__((noinline)) double game_one(double x) { return library_work(x, 3000000) + 1; }
__attribute__((noinline)) double game_two(double x) { return library_work(x, 1000000) + 1; }
__attribute__((noinline)) double game_own(double x) { for (long i = 0; i < 4000000; i++) x = x * 0.9999999 + 1e-9; return x; }
static void *work(void *id)
{
    *(volatile int *)id = syscall(SYS_gettid);
    double x = 1;
    while (!over) x = game_own(game_two(game_one(x)));
    sink = x;
    return 0;
}

static void rest(double seconds)
{
    struct timespec t = {(long)seconds, (long)(seconds * 1e9) % 1000000000}, left;
    while (nanosleep(&t, &left)) t = left;
}

int main(int count_, char **path)
{
    void *functions[256] = {0};
    functions[171] = length_of, functions[203] = part_of;
    void *const *const table = functions;
    Env env = &table;
    library_work = dlsym(dlopen(path[1], RTLD_NOW), "library_work");

    /* the numbers the game's library shares */
    char *room = mmap(0, 0x12400000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    game = (uint64_t)room;
    Shared *s = (Shared *)(room + SHARED_AT);
    s->main_thread = 77, s->fast_cores = 0xf0, s->all_cores = 0xff;
    check("main thread and cores", Java_com_sekironative_port_PerfLog_mainThread(env, 0) == 77
          && Java_com_sekironative_port_Cores_which(env, 0, 0) == 0xf0
          && Java_com_sekironative_port_Cores_which(env, 0, 1) == 0xff);
    s->frames = 100, s->shown_at = 5000000000;
    Java_com_sekironative_port_Cores_rate(env, 0);
    s->frames = 125, s->shown_at = 7500000000;
    int rate = Java_com_sekironative_port_Cores_rate(env, 0);
    check("25 frames in 2.5 s are 10 a second", rate == 10000);
    check("no frame, no rate", Java_com_sekironative_port_Cores_rate(env, 0) == 0);
    Java_com_sekironative_port_Cores_placeLater(env, 0, 0x30, 0x7f);
    check("cores for later threads", *(uint64_t *)(room + 0x1235d8b8) == 0x30 && *(uint64_t *)(room + 0x1235d838) == 0x7f);
    int me[] = {1, (int)syscall(SYS_gettid)};
    uint64_t cores = 0;
    Java_com_sekironative_port_Cores_place(env, 0, me, 1);
    syscall(SYS_sched_getaffinity, 0l, 8l, &cores);
    check("a thread moved to core 0", cores == 1);
    Java_com_sekironative_port_Cores_place(env, 0, me, 3);
    Java_com_sekironative_port_PerfLog_counts(env, 0, 10);
    s->frames += 95, s->main.waits += 950, s->main.wakes += 285;
    Java_com_sekironative_port_PerfLog_counts(env, 0, 10);
    printf("      %s", strchr(noted, '\n') + 1);
    check("numbers of a frame", strstr(noted, "9.5 frames/s | main thread in a frame: 10 waits (0 asleep), 0 signals (3 wake") != 0);

    /* samples: the test's own functions play the game's, listed in a table like .eh_frame_hdr */
    void *parts[] = {game_one, game_two, game_own, work, rest};
    game = (uint64_t)game_one - 0x9000000;
    static struct { uint32_t head[3]; int32_t rows[5][2]; } list = {{0, 0, 5}};
    printf("      functions of the test: ");
    for (int i = 0; i < 5; i++) printf("%lx ", (unsigned long)parts[i] - (unsigned long)game);
    printf("\n");
    /* function_at() reads the table at a fixed place, which has to exist: map it there */
    uint64_t at = (game + FUNCTIONS) & ~0xfffful;
    void *got = mmap((void *)at, 0x20000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED, -1, 0);
    check("room for the list of functions", got == (void *)at);
    for (int i = 0; i < 5; i++) list.rows[i][0] = (int32_t)((uint64_t)parts[i] - game - FUNCTIONS);
    for (int i = 0; i < 5; i++)                                             /* sorted, like the real one */
        for (int j = i + 1; j < 5; j++)
            if (list.rows[j][0] < list.rows[i][0]) { int32_t t = list.rows[i][0]; list.rows[i][0] = list.rows[j][0]; list.rows[j][0] = t; }
    memcpy((void *)(game + FUNCTIONS), &list, sizeof list);

    int ids[3] = {0}, kinds[] = {3, 0, 1, 1};
    pthread_t threads[2];
    for (int i = 0; i < 2; i++) pthread_create(&threads[i], 0, work, &ids[1 + i]);
    while (!*(volatile int *)&ids[1] || !*(volatile int *)&ids[2]) {}
    int who[] = {3, ids[1], ids[2], 999999};
    noted[0] = 0;
    Java_com_sekironative_port_PerfLog_watch(env, 0, who, kinds);
    check("a timer for each thread that exists", timer_count == 2);
    rest(4);
    uint32_t taken = count;
    Java_com_sekironative_port_PerfLog_report(env, 0);
    rest(0.3);
    check("no samples after the report", count == taken);
    over = 1;
    pthread_join(threads[0], 0), pthread_join(threads[1], 0);
    printf("%s", noted);
    char one[40], two[40], own[40];
    sprintf(one, "libbusy.so<%x ", (unsigned)((uint64_t)game_one - game));
    sprintf(two, "libbusy.so<%x ", (unsigned)((uint64_t)game_two - game));
    sprintf(own, " %x ", (unsigned)((uint64_t)game_own - game));
    double a = 0, b = 0, c = 0;
    char *at_one = strstr(noted, one), *at_two = strstr(noted, two), *at_own = strstr(noted, own);
    if (at_one) a = atof(at_one + strlen(one));
    if (at_two) b = atof(at_two + strlen(two));
    if (at_own) c = atof(at_own + strlen(own));
    check("three times as long in the library for one caller as for the other", a > 25 && b > 8 && a / b > 2.4 && a / b < 3.6);
    check("the game's own function by its address", c > 25);

    /* the real table: every function's middle leads to its start */
    if (count_ > 2) {
        int file = (open)(path[2], O_RDONLY);
        long size = lseek(file, 0, SEEK_END), right = 0, wrong = 0;
        game = (uint64_t)mmap(0, size, PROT_READ, MAP_PRIVATE, file, 0);
        const int32_t *rows = (const int32_t *)(game + FUNCTIONS + 12);
        uint32_t n = *(const uint32_t *)(game + FUNCTIONS + 8);
        for (uint32_t i = 0; i + 1 < n; i++) {
            uint32_t start = FUNCTIONS + rows[2 * i], next = FUNCTIONS + rows[2 * i + 2];
            if (next > start) *(function_at(start + (next - start) / 2) == start ? &right : &wrong) += 1;
        }
        printf("      %ld functions\n", right + wrong);
        check("each found by an address inside it", right > 400000 && !wrong);
        uint64_t real = game;
        game = 0;
        shared();
        check("the library found among the process's maps", game == real);
    }
    return bad;
}
#endif
