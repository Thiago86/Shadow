/*
 * Stress test of native/sync.c: threads that hand each other events, semaphores, mutexes, locks
 * and barriers in every combination the game uses, checking that nothing is lost, taken twice
 * or left asleep. Runs on the computer, and with qemu-aarch64 as the ARM code:
 *
 *   gcc -O2 -DFUTEX=202 -pthread scripts/synctest.c -o /tmp/synctest && /tmp/synctest
 *   aarch64-linux-gnu-gcc -O2 -march=armv8.2-a+rcpc -static -pthread scripts/synctest.c \
 *       -o /tmp/synctest.arm && qemu-aarch64-static /tmp/synctest.arm
 */
#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <pthread.h>
#include <sched.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/syscall.h>

static __thread int64_t my_times[8];
int64_t *wait_times(void) { return my_times; }
void *operator_new(unsigned long size) { return malloc(size); }
void operator_delete(void *at, unsigned long size) { (void)size; free(at); }

#define Time SyncTime
#define gettid sync_gettid
#define pthread_self sync_self
#define pthread_mutex_lock sync_mutex_lock
#define pthread_mutex_trylock sync_mutex_trylock
#define pthread_mutex_unlock sync_mutex_unlock
#define syscall sync_syscall
#define sched_yield sync_yield
#define nanosleep sync_nanosleep
#ifndef __aarch64__
static inline uint64_t ticks(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000000000ull + t.tv_nsec;
}
static inline uint64_t ticks_per_second(void) { return 1000000000; }
static __thread int is_main;
static inline int on_main(void) { return is_main; }
static inline void moment(void) { __builtin_ia32_pause(); }
static inline int watch(int *at, int old)
{
    for (int i = 0; i < 50 && __atomic_load_n(at, __ATOMIC_ACQUIRE) == old; i++) __builtin_ia32_pause();
    return __atomic_load_n(at, __ATOMIC_ACQUIRE);
}
#endif
#include "../native/sync.c"
#include "../native/perf/helper.h"
#undef gettid
#undef pthread_self
#undef pthread_mutex_lock
#undef pthread_mutex_trylock
#undef pthread_mutex_unlock
#undef syscall
#undef sched_yield
#undef nanosleep
Shared shared;

/* ---- the engine's side ---- */
int kernel_lock[16], handle_lock[16];
Node *handle_root;
int sync_mutex_lock(void *m) { return pthread_mutex_lock(m); }
int sync_mutex_trylock(void *m) { return pthread_mutex_trylock(m); }
int sync_mutex_unlock(void *m) { return pthread_mutex_unlock(m); }
uint64_t sync_self(void) { return (uint64_t)pthread_self(); }
int sync_gettid(void) { return syscall(SYS_gettid); }
int sync_yield(void) { return sched_yield(); }
int sync_nanosleep(const Time *time, Time *left) { return nanosleep((const void *)time, (void *)left); }
static atomic_long futex_waits, futex_wakes, futex_empty;
long sync_syscall(long number, ...)
{
    __builtin_va_list a;
    __builtin_va_start(a, number);
    int *at = __builtin_va_arg(a, int *);
    int operation = __builtin_va_arg(a, int), value = __builtin_va_arg(a, int);
    void *time = __builtin_va_arg(a, void *);
    __builtin_va_end(a);
    long result = syscall(SYS_futex, at, operation, value, time, 0, 0);
    if ((operation & 127) == 0) futex_waits++;
    else if (result) futex_wakes++;
    else futex_empty++;
    return result < 0 ? -errno : result;
}

static __thread struct { char cpu[0x4400]; } my_cpu;
static __thread char my_teb[256];
char *sn_thread_self(void)
{
    *(char **)(my_cpu.cpu + 0x2340) = my_teb;
    return my_cpu.cpu;
}
Object *k_thread_obj(void *thread) { (void)thread; return 0; }
void add_waiter(Waiter ***vector, Waiter **waiter)
{
    Waiter **first = vector[0], **end = vector[1], **room = vector[2];
    if (end == room) {
        long n = end - first, more = n ? 2 * n : 1;
        first = realloc(first, more * sizeof *first);
        vector[0] = first;
        vector[2] = first + more;
        end = first + n;
    }
    *end = *waiter;
    vector[1] = end + 1;
}

static atomic_int alive;
static void gone(Object *o) { alive--; free(o->first); memset(o, 0xdd, sizeof *o); free(o); }
static int event_signaled(Object *o) { return o->set; }
static void event_acquire(Object *o) { if (!o->manual) o->set = 0; }
static int count_signaled(Object *o) { return o->count > 0; }
static void count_acquire(Object *o) { o->count--; }
static int my_id(void) { static __thread int id; if (!id) id = syscall(SYS_gettid); return id; }
/* a mutex: count is its owner's thread, most how often it holds it */
static int mutex_signaled(Object *o) { return !o->count || o->count == my_id(); }
static void mutex_acquire(Object *o) { o->count = my_id(); o->most++; }
static int thread_signaled(Object *o) { return o->set; }
static void nothing(Object *o) { (void)o; }
#define F(f) (void *)f
void *const event_type[] = {F(gone), F(gone), F(event_signaled), F(event_acquire)};
void *const semaphore_type[] = {F(gone), F(gone), F(count_signaled), F(count_acquire)};
void *const mutex_type[] = {F(gone), F(gone), F(mutex_signaled), F(mutex_acquire)};
void *const thread_type[] = {F(gone), F(gone), F(thread_signaled), F(nothing)};

static uint64_t last_handle = 0x100;
static Node *nodes[100000];
static uint64_t open_handle(void *const *type, int a, int b)
{
    Object *o = aligned_alloc(16, 64);
    memset(o, 0, 64);
    o->type = type;
    o->refs = 1;
    if (type == event_type || type == thread_type) o->manual = a, o->set = b;
    else o->count = a, o->most = b;
    alive++;
    Node *n = calloc(1, sizeof *n);
    pthread_mutex_lock((void *)handle_lock);
    uint64_t handle = last_handle += 4;
    n->handle = handle;
    n->object = o;
    nodes[handle / 4] = n;
    Node **at = &handle_root;
    /* a balanced tree is the engine's business; any search tree will do. Handles go up, so mix. */
    while (*at) at = &(*at)->child[(*at)->handle < handle];
    *at = n;
    pthread_mutex_unlock((void *)handle_lock);
    return handle;
}
static void close_handle(uint64_t handle)
{
    pthread_mutex_lock((void *)handle_lock);
    Node *n = nodes[handle / 4];
    Object *o = n->object;
    n->object = 0;
    if (handle_slots) __atomic_store_n(&handle_slots[handle / 4 % SLOTS], 0, __ATOMIC_RELEASE);
    pthread_mutex_unlock((void *)handle_lock);
    if (__atomic_fetch_sub(&o->refs, 1, __ATOMIC_ACQ_REL) == 1) gone(o);
}
static uint32_t wait_one(uint64_t h, uint32_t ms) { return wait_objects(1, &h, 0, ms); }
static int release(uint64_t h, int n)
{
    Cpu *cpu = (Cpu *)sn_thread_self();
    cpu->rcx = h, cpu->rdx = n, cpu->r8 = 0;
    release_semaphore(cpu);
    return cpu->rax;
}
static void reset(uint64_t h)
{
    Cpu *cpu = (Cpu *)sn_thread_self();
    cpu->rcx = h;
    reset_event(cpu);
}
/* std::function<void()> as the engine passes it */
struct Function { void *const *table; Object *o; };
static void change_mutex(struct Function *f)
{
    if (f->o->count == my_id() && !--f->o->most) f->o->count = 0;
}
static void change_thread(struct Function *f) { f->o->set = 1; }
static void signal_with(uint64_t h, void (*change)(struct Function *))
{
    void *const table[7] = {0, 0, 0, 0, 0, 0, F(change)};
    struct Function f = {table, object_of(h)};
    void *const holder[5] = {0, 0, 0, 0, &f};
    signal_object(f.o, holder);
}

/* ---- tests ---- */
static int bad;
#define CHECK(what, ok) do { int good = (ok); printf("%-6s %s\n", good ? "ok" : "FAILED", what); fflush(stdout); bad += !good; } while (0)
static unsigned next(unsigned *seed) { return *seed = *seed * 1103515245 + 12345, *seed >> 16; }
static pthread_t threads[64];
static void run(int n, void *(*f)(void *)) { for (long i = 0; i < n; i++) pthread_create(&threads[i], 0, f, (void *)i); }
static void join(int n) { for (int i = 0; i < n; i++) pthread_join(threads[i], 0); }
static int scale = 1;

static uint64_t jobs, done;
static atomic_long taken, given;
static atomic_int stop;
static void *worker(void *arg)
{
    unsigned seed = (long)arg + 1;
    for (;;) {
        uint32_t r = wait_one(jobs, next(&seed) % 4 ? FOREVER : 1);
        if (r == NOT_YET) continue;
        if (stop) return 0;
        taken++;
        if (next(&seed) % 64 == 0) usleep(next(&seed) % 100);
        release(done, 1);
    }
}
static void job_queue(void)
{
    jobs = open_handle(semaphore_type, 0, 1 << 30);
    done = open_handle(semaphore_type, 0, 1 << 30);
    run(6, worker);
    unsigned seed = 7;
    long sent = 0, back = 0;
    for (int i = 0; i < 20000 / scale; i++) {
        int n = 1 + next(&seed) % 8;
        for (int k = 0; k < n; k++) release(jobs, 1);
        sent += n;
        for (int k = 0; k < n; k++) back += wait_one(done, FOREVER) == 0;
    }
    CHECK("job queue: every job done once", taken == sent && back == sent);
    stop = 1;
    release(jobs, 6);
    join(6);
    stop = 0;
    close_handle(jobs);
    close_handle(done);
}

static uint64_t ping, pong;
static void *ponger(void *arg)
{
    (void)arg;
    for (int i = 0; i < 100000 / scale; i++) {
        wait_one(ping, FOREVER);
        set_event(pong);
    }
    return 0;
}
static void ping_pong(void)
{
    ping = open_handle(event_type, 0, 0), pong = open_handle(event_type, 0, 0);
    run(1, ponger);
    int ok = 1;
    for (int i = 0; i < 100000 / scale; i++) {
        set_event(ping);
        ok &= wait_one(pong, FOREVER) == 0;
    }
    join(1);
    CHECK("events back and forth", ok && wait_one(ping, 0) == NOT_YET && wait_one(pong, 0) == NOT_YET);
    close_handle(ping);
    close_handle(pong);
}

/* the drawing threads' barrier: the last one to arrive opens the gate for the others */
#define TEAM 7
static uint64_t gate[2];
static atomic_int arrived[2], phase_errors;
static int shared_step;
static void *team(void *arg)
{
    unsigned seed = (long)arg;
    for (int i = 0; i < 20000 / scale; i++) {
        int side = i & 1;
        if (++arrived[side] == TEAM) {
            shared_step = i;
            arrived[side] = 0;
            reset(gate[!side]);
            set_event(gate[side]);
        } else {
            wait_one(gate[side], FOREVER);
        }
        if (shared_step != i && shared_step != i + 1) phase_errors++;
        if (next(&seed) % 512 == 0) usleep(20);
    }
    return 0;
}
static void barrier(void)
{
    gate[0] = open_handle(event_type, 1, 0), gate[1] = open_handle(event_type, 1, 0);
    run(TEAM, team);
    join(TEAM);
    CHECK("barrier of 7 threads", !phase_errors);
    close_handle(gate[0]);
    close_handle(gate[1]);
}

/* threads that wait for any or all of several objects, with and without time limits, while others
 * signal them: every unit is taken exactly once */
#define KINDS 6
static uint64_t some[KINDS];
static atomic_long got[KINDS], put[KINDS];
static atomic_int feeding;
static void *chooser(void *arg)
{
    unsigned seed = 100 + (long)arg;
    while (1) {
        uint64_t h[4];
        int which[4], n = 1 + next(&seed) % 4, all = next(&seed) % 3 == 0, first = next(&seed) % KINDS;
        for (int i = 0; i < n; i++) which[i] = (first + i) % KINDS, h[i] = some[which[i]];
        uint32_t ms = (unsigned[]){0, 1, 2, 5}[next(&seed) % 4];
        uint32_t r = wait_objects(n, h, all, ms);
        if (r == NOT_YET) {
            if (!feeding) return 0;
        } else if (all) {
            for (int i = 0; i < n; i++) got[which[i]]++;
        } else {
            got[which[r]]++;
        }
    }
}
static void *feeder(void *arg)
{
    unsigned seed = 200 + (long)arg;
    for (int i = 0; i < 40000 / scale; i++) {
        int k = next(&seed) % KINDS, n = 1 + next(&seed) % 3;
        release(some[k], n);
        put[k] += n;
        if (next(&seed) % 16 == 0) usleep(next(&seed) % 60);
    }
    return 0;
}
static void any_and_all(void)
{
    for (int i = 0; i < KINDS; i++) some[i] = open_handle(semaphore_type, 0, 1 << 30);
    feeding = 1;
    pthread_t feeders[3];
    for (long i = 0; i < 3; i++) pthread_create(&feeders[i], 0, feeder, (void *)i);
    run(8, chooser);
    for (int i = 0; i < 3; i++) pthread_join(feeders[i], 0);
    feeding = 0;
    join(8);
    int ok = 1;
    for (int i = 0; i < KINDS; i++) {
        long left = 0;
        while (wait_one(some[i], 0) == 0) left++;
        ok &= got[i] + left == put[i];
        Object *o = object_of(some[i]);
        ok &= o->first == o->end && o->refs == 1;
        close_handle(some[i]);
    }
    CHECK("waits for any and all with time limits: nothing lost or taken twice", ok);
}

/* one event, many waiters: each signal lets exactly one go */
static uint64_t turn, passed;
static atomic_long passes;
static void *turner(void *arg)
{
    (void)arg;
    while (1) {
        wait_one(turn, FOREVER);
        if (stop) {
            set_event(turn);
            return 0;
        }
        passes++;
        set_event(passed);
    }
}
static void one_at_a_time(void)
{
    turn = open_handle(event_type, 0, 0), passed = open_handle(event_type, 0, 0);
    run(8, turner);
    int ok = 1;
    for (int i = 1; i <= 50000 / scale; i++) {
        set_event(turn);
        wait_one(passed, FOREVER);
        ok &= passes == i;
    }
    CHECK("one signal, one of 8 waiting threads", ok);
    stop = 1;
    set_event(turn);
    join(8);
    stop = 0;
    close_handle(turn);
    close_handle(passed);
}

/* mutexes belong to a thread, so those waits go another way */
static uint64_t mutex, quit;
static long guarded;
static atomic_int inside, overlaps;
static void *holder(void *arg)
{
    unsigned seed = (long)arg + 5;
    for (int i = 0; i < 10000 / scale;) {
        uint64_t h[2] = {mutex, quit};
        uint32_t r = next(&seed) % 2 ? wait_one(mutex, FOREVER) : wait_objects(2, h, 0, 3);
        if (r == NOT_YET) continue;
        if (r) return (void *)1;
        if (++inside != 1) overlaps++;
        guarded++;
        int twice = next(&seed) % 4 == 0;
        if (twice) wait_one(mutex, FOREVER);
        inside--;
        if (twice) signal_with(mutex, change_mutex);
        signal_with(mutex, change_mutex);
        i++;
    }
    return 0;
}
static void mutexes(void)
{
    mutex = open_handle(mutex_type, 0, 0), quit = open_handle(event_type, 1, 0);
    run(6, holder);
    join(6);
    CHECK("mutex: one owner at a time", !overlaps && guarded == 6 * (10000 / scale));
    close_handle(mutex);
    close_handle(quit);
}

static CriticalSection section;
static struct { uint64_t vt; int held; } game_lock;
static long counted, counted_too;
static void *locker(void *arg)
{
    Cpu *cpu = (Cpu *)sn_thread_self();
    THREAD_ID(cpu) = 1000 + (long)arg;
    for (int i = 0; i < 100000 / scale; i++) {
        cpu->rcx = (uint64_t)&section;
        enter_critical_section(cpu);
        if (i % 8 == 0) {
            enter_critical_section(cpu);
            leave_critical_section(cpu);
        }
        if (section.owning_thread != 1000 + (uint64_t)(long)arg || section.recursion != 1) overlaps++;
        counted++;
        leave_critical_section(cpu);
        cpu->rcx = (uint64_t)&game_lock;
        spin_lock(cpu);
        counted_too++;
        __atomic_store_n(&game_lock.held, 0, __ATOMIC_RELEASE);
    }
    if (cpu->rsp % 8) overlaps++;
    return 0;
}
static void locks(void)
{
    overlaps = 0;
    run(8, locker);
    join(8);
    CHECK("critical sections", !overlaps && counted == 8 * (100000 / scale) && !section.owning_thread
          && !section.lock_count && !section.recursion && !section.lock->state);
    CHECK("the game's spin locks", counted_too == 8 * (100000 / scale));
}

/* objects closed while others still wait for them, and handles that are gone */
static void *late(void *arg) { return (void *)(long)wait_one((uint64_t)arg, 2000); }
static void closing(void)
{
    int ok = 1;
    for (int i = 0; i < 3000 / scale; i++) {
        uint64_t h = open_handle(i % 2 ? event_type : thread_type, 1, 0);
        pthread_create(&threads[0], 0, late, (void *)h);
        pthread_create(&threads[1], 0, late, (void *)h);
        if (i % 3 == 0) usleep(30);
        void *a, *b;
        if (i % 2) set_event(h);
        else signal_with(h, change_thread);
        pthread_join(threads[0], &a);
        pthread_join(threads[1], &b);
        ok &= !a && !b;
        close_handle(h);
        ok &= wait_one(h, 0) == FAILED && !set_event(h) && *(int *)(my_teb + 0x68) == 6;
    }
    CHECK("closing, and closed handles are refused", ok && alive == 0);
}

static void limits(void)
{
    uint64_t e = open_handle(event_type, 0, 0), s = open_handle(semaphore_type, 1, 2);
    int ok = 1;
    for (int ms = 0; ms < 60; ms += 7) {
        struct timespec a, b;
        clock_gettime(CLOCK_MONOTONIC, &a);
        ok &= wait_one(e, ms) == NOT_YET;
        clock_gettime(CLOCK_MONOTONIC, &b);
        double took = (b.tv_sec - a.tv_sec) * 1e3 + (b.tv_nsec - a.tv_nsec) / 1e6;
        if (took < ms * 0.98 || took > ms * 1.03 + 40) printf("       %d ms took %.2f\n", ms, took), ok = 0;
    }
    CHECK("time limits", ok);
    ok = release(s, 1) && !release(s, 1) && *(int *)(my_teb + 0x68) == 298;
    ok &= wait_one(s, 0) == 0 && wait_one(s, 0) == 0 && wait_one(s, 0) == NOT_YET;
    uint64_t many[65] = {0};
    ok &= wait_objects(0, many, 0, 0) == FAILED && wait_objects(65, many, 0, 0) == FAILED && *(int *)(my_teb + 0x68) == 87;
    CHECK("semaphore's limit, bad calls", ok);
    close_handle(e);
    close_handle(s);
}

static void *helper(void *none)
{
    wake_for_main(&shared);
    return none;
}

int main(int argc, char **argv)
{
    scale = argc > 1 ? atoi(argv[1]) : 1;
#ifdef __aarch64__
    __asm__("mrs %0, tpidr_el0" : "=r"(main_thread_pointer));
#else
    is_main = 1;
#endif
    for (int with = 0; with < 3; with++) {
        static const char *const kinds[] = {"without the table of handles", "with it", "and with a helper that wakes"};
        printf("-- %s\n", kinds[with]);
        if (with == 2) {
            pthread_t thread;
            pthread_create(&thread, 0, helper, 0);
            while (!__atomic_load_n(&shared.helper, __ATOMIC_ACQUIRE)) usleep(100);
        }
        if (with == 1) handle_slots = calloc(SLOTS, 8);
        taken = 0, passes = 0, guarded = 0, counted = counted_too = 0;
        limits();
        job_queue();
        ping_pong();
        barrier();
        one_at_a_time();
        any_and_all();
        for (int i = 0; i < KINDS; i++) got[i] = put[i] = 0;
        mutexes();
        locks();
        closing();
    }
    printf("system calls: %ld waits, %ld wakes, %ld wakes for nobody\n", (long)futex_waits, (long)futex_wakes, (long)futex_empty);
    printf("main thread: %u waits, %u asleep, %u signals, %u wakes\n", shared.main.waits, shared.main.sleeps, shared.main.signals, shared.main.wakes);
    printf("helper: woke %u, %s\n", shared.woken, shared.woken == shared.pushed ? "none left" : "SOME LEFT");
    return bad;
}
