/*
 * Windows events, semaphores and critical sections, in place of the engine's own versions
 * (see scripts/pacing.py). The game's 40 threads hand each other work through these thousands
 * of times a frame, and on phones that took more processor time than anything else:
 *
 * - A signal woke every thread that waited for the object, also when only one could go on. The
 *   others found nothing, and went back to sleep. All of them needed the same lock to look.
 *   Now the signal gives the object to as many threads as it is for, and only wakes those.
 * - Every call looked its handle up in a tree under another lock. Now a table remembers it.
 * - A thread that waits stays on its core for as long as such waits usually take, asleep in the
 *   processor instead of in the kernel, so it goes on within a microsecond.
 */
#include "shared.h"

typedef struct { long sec, nsec; } Time;
typedef struct Waiter Waiter;

typedef struct {
    void *const *type;                      /* its functions */
    int refs, signaler, signals;
    int typical;                            /* how long waits for it take, us (was unused) */
    Waiter **first, **end, **room;          /* std::vector of the threads that wait for it */
    union {
        struct { uint8_t manual, set; };                    /* event */
        struct { int count, most; };                        /* semaphore */
    };
} Object;

struct Waiter {
    int state, result, granted, all, direct, n;
    Object **objects;
    Waiter *next;
};
enum { AWAKE, ASLEEP, GRANTED, LOOK };      /* Waiter.state */

/* The processor of the emulated PC, as far as it is used here; the engine's thread around it. */
typedef struct {
    uint64_t rax, rcx, rdx, rbx, rsp, others[11], r8;
} Cpu;
#define THREAD_ID(cpu) (*(uint32_t *)((char *)(cpu) + 0x43e0))

typedef struct { int state; uint64_t owner; int depth; } Lock;
typedef struct {
    uint64_t debug;
    int lock_count, recursion;
    uint64_t owning_thread;
    Lock *lock;                             /* Windows' LockSemaphore */
} CriticalSection;

typedef struct Node { struct Node *child[2], *parent; uint64_t black, handle; Object *object; } Node;

#define CURRENT_THREAD ((uint64_t)-2)
#define FOREVER 0xffffffffu
#define NOT_YET 0x102u                      /* WAIT_TIMEOUT */
#define FAILED 0xffffffffu
#define SLOTS 1024

/* libsekiro.so and libc, placed by pacing.ld */
extern int kernel_lock[], handle_lock[];                    /* std::mutex */
extern Node *handle_root;
extern void *const event_type[], *const semaphore_type[], *const mutex_type[];
extern int pthread_mutex_lock(void *), pthread_mutex_trylock(void *), pthread_mutex_unlock(void *);
extern uint64_t pthread_self(void);
extern long syscall(long number, ...);
extern int gettid(void), sched_yield(void), nanosleep(const Time *time, Time *left);
extern void *operator_new(unsigned long size);
extern void operator_delete(void *at, unsigned long size);
extern char *sn_thread_self(void);
extern Object *k_thread_obj(void *thread);
extern void add_waiter(Waiter ***vector, Waiter **waiter);  /* std::vector::push_back */
extern int64_t *wait_times(void);                           /* entry.S: this thread's, ns */

extern Shared shared;
#include "arm.h"

uint64_t *handle_slots;                     /* SLOTS of them, from boost.c */
uint64_t main_thread_pointer;

#define READ(at) __atomic_load_n(at, __ATOMIC_RELAXED)
#define WRITE(at, value) __atomic_store_n(at, value, __ATOMIC_RELAXED)
#define ACQUIRE(at) __atomic_load_n(at, __ATOMIC_ACQUIRE)
#define SWAP(at, value) __atomic_exchange_n(at, value, __ATOMIC_ACQ_REL)
#define COUNT(what) do { if (on_main()) shared.main.what++; } while (0)

#ifdef __aarch64__                          /* as in arm.h */
static inline int on_main(void)
{
    uint64_t t;
    __asm__("mrs %0, tpidr_el0" : "=r"(t));
    return t == main_thread_pointer;
}

static inline void moment(void)             /* some 10 ns */
{
    __asm__ volatile("isb");
}
#endif

static long futex(int *at, int operation, int value, const Time *time)
{
    return syscall(FUTEX, at, operation | 128, value, time, 0ul, 0);
}

__attribute__((noinline)) static void lock(void)
{
    for (int i = 0; i < 200; i++) {
        if (!(READ((uint16_t *)kernel_lock) & 3) && !pthread_mutex_trylock(kernel_lock)) return;
        moment();
    }
    pthread_mutex_lock(kernel_lock);
}

static void unlock(void)
{
    pthread_mutex_unlock(kernel_lock);
}

__attribute__((noinline)) static uint32_t failed(int error)
{
    char *thread = sn_thread_self();
    if (thread) *(int *)(*(char **)(thread + 0x2340) + 0x68) = error;     /* GetLastError */
    return FAILED;
}

/* The handle's object, from the engine's tree. A slot keeps the object's address / 16 in its
 * low 44 bits and the rest of the handle above. Handles only go up, so a slot never goes stale;
 * entry.S empties it when the handle is closed, under the same lock. */
__attribute__((noinline)) static Object *find(uint64_t handle)
{
    if (handle == CURRENT_THREAD) {
        char *thread = sn_thread_self();
        return thread ? k_thread_obj(thread) : 0;
    }
    pthread_mutex_lock(handle_lock);
    Node *node = handle_root;
    while (node && node->handle != handle) node = node->child[node->handle < handle];
    Object *object = node ? node->object : 0;
    uint64_t address = (uint64_t)object;
    if (object && handle_slots && !(handle & 3) && !(handle >> 32) && !(address & 15) && !(address >> 48))
        __atomic_store_n(&handle_slots[handle / 4 % SLOTS],
                         address >> 4 | handle / 4 / SLOTS << 44, __ATOMIC_RELEASE);
    pthread_mutex_unlock(handle_lock);
    return object;
}

static inline Object *object_of(uint64_t handle)
{
    uint64_t slot = handle_slots ? ACQUIRE(&handle_slots[handle / 4 % SLOTS]) : 0;
    if (slot && slot >> 44 == handle / 4 / SLOTS && !(handle & 3)) return (Object *)(slot << 20 >> 16);
    return find(handle);
}

static int signaled(Object *o)
{
    if (o->type == event_type) return o->set;
    if (o->type == semaphore_type) return o->count > 0;
    return ((int (*)(Object *))o->type[2])(o) & 1;
}

static void take(Object *o)
{
    if (o->type == event_type) o->set &= o->manual;
    else ((void (*)(Object *))o->type[3])(o);
}

/* Takes one of the objects, or all, if possible now. Returns its number, or NOT_YET. */
__attribute__((noinline)) static uint32_t try_all(Object **objects, int n, int all)
{
    for (int i = 0; i < n; i++) {
        if (signaled(objects[i]) != !all) continue;
        if (all) return NOT_YET;
        take(objects[i]);
        return i;
    }
    if (!all) return NOT_YET;
    for (int i = 0; i < n; i++) take(objects[i]);
    return 0;
}

__attribute__((noinline)) static void remove_waiter(Waiter *w)
{
    for (int i = 0; i < w->n; i++) {
        Object *o = w->objects[i];
        Waiter **at = o->first;
        while (at < o->end && *at != w) at++;
        if (at == o->end) continue;
        while (++at < o->end) at[-1] = *at;
        o->end--;
    }
}

/* With the lock held, after o was signaled: gives it to the threads that waited longest, and
 * returns those, for wake(). */
__attribute__((noinline)) static Waiter *grant(Object *o)
{
    Waiter *granted = 0, **last = &granted;
    for (Waiter **at = o->first; at < o->end;) {
        Waiter *w = *at;
        if (!w->direct) {                   /* it has to look itself */
            if (SWAP(&w->state, LOOK) == ASLEEP) futex(&w->state, 1, 1, 0);
            at++;
            continue;
        }
        if (!signaled(o)) break;
        int result = 0;
        if (w->all) {
            if (try_all(w->objects, w->n, 1) == NOT_YET) {
                at++;
                continue;
            }
        } else {
            while (w->objects[result] != o) result++;
            take(o);
        }
        w->result = result;
        w->granted = 1;
        remove_waiter(w);                   /* the next one moves to `at` */
        w->next = 0;
        *last = w;
        last = &w->next;
    }
    return granted;
}

/* Waking a thread is a system call of some 25 us, and the main thread woke nearly 200 a frame.
 * A helper on one of the slow cores (native/perf) does it instead, if it keeps up. Waking a
 * thread twice, or one that went on already, does nothing. */
__attribute__((noinline)) static void main_wakes(int *at)
{
    uint32_t n = shared.pushed;
    if (READ(&shared.helper) == HELPER_AWAKE && n - ACQUIRE(&shared.woken) < 8) {
        WRITE(&shared.to_wake[n % 16], at);
        __atomic_store_n(&shared.pushed, n + 1, __ATOMIC_RELEASE);
        __atomic_thread_fence(__ATOMIC_SEQ_CST);
        if (READ(&shared.helper) == HELPER_AWAKE) return;
    }
    futex(at, 1, 1, 0);
    int asleep = HELPER_ASLEEP;
    if (__atomic_compare_exchange_n(&shared.helper, &asleep, HELPER_AWAKE, 0, __ATOMIC_ACQ_REL, __ATOMIC_RELAXED))
        futex(&shared.helper, 1, 1, 0);
}

/* Before the main thread waits: what the helper has not got to yet. */
__attribute__((noinline)) static void help_helper(void)
{
    for (uint32_t i = ACQUIRE(&shared.woken); i != shared.pushed; i++) futex(shared.to_wake[i % 16], 1, 1, 0);
}

/* Without the lock. A granted thread may be gone as soon as its state is written. */
__attribute__((noinline)) static void wake(Waiter *w)
{
    COUNT(signals);
    while (w) {
        Waiter *next = w->next;
        if (SWAP(&w->state, GRANTED) == ASLEEP) {
            COUNT(wakes);
            if (on_main()) main_wakes(&w->state);
            else futex(&w->state, 1, 1, 0);
        }
        w = next;
    }
}

/* How long to stay on the core, in us, for a wait on an object whose waits usually take
 * `typical` us. Going to sleep and waking up costs some 50 to 100 us, and the thread that wakes
 * this one 5 to 10. Everything waits for the main thread, so it stays longer. */
static uint32_t patience(uint32_t typical)
{
    if (on_main()) return typical < 300 ? 300 : 50;
    return typical < 60 ? 80 : typical < 150 ? 200 : 15;
}

__attribute__((noinline)) static uint32_t sleep_until_granted(Waiter *me, uint64_t start, uint32_t timeout)
{
    uint64_t second = ticks_per_second();
    uint64_t deadline = timeout == FOREVER ? ~0ull : start + timeout * second / 1000;
    uint64_t stay = patience(READ(&me->objects[0]->typical)) * second / 1000000;
    for (;;) {
        uint64_t until = ticks() + stay;
        if (until > deadline) until = deadline;
        int state;
        while ((state = watch(&me->state, AWAKE)) == AWAKE && ticks() < until) {}
        if (state == AWAKE) {
            __atomic_compare_exchange_n(&me->state, &state, ASLEEP, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
            if (state == AWAKE) {
                COUNT(sleeps);
                Time left, *limit = 0;
                do {
                    if (timeout != FOREVER) {
                        uint64_t now = ticks();
                        if (now >= deadline) break;
                        uint64_t ns = (deadline - now) * 1000 / (second / 1000000);
                        left.sec = ns / 1000000000;
                        left.nsec = ns % 1000000000;
                        limit = &left;
                    }
                    futex(&me->state, 0, ASLEEP, limit);
                } while ((state = ACQUIRE(&me->state)) == ASLEEP);
            }
        }
        if (state == GRANTED) return me->result;

        /* Time is up, or an object that only this thread can take was signaled. */
        lock();
        if (me->granted) {
            unlock();
            while (ACQUIRE(&me->state) != GRANTED) sched_yield();
            return me->result;
        }
        uint32_t result = try_all(me->objects, me->n, me->all);
        if (result != NOT_YET || ticks() >= deadline) {
            remove_waiter(me);
            unlock();
            return result;
        }
        WRITE(&me->state, AWAKE);
        unlock();
    }
}

/* WaitForSingleObject and WaitForMultipleObjects */
uint32_t wait_objects(uint32_t n, const uint64_t *handles, int all, uint32_t timeout)
{
    Object *objects[64];
    if (n - 1 >= 64) return failed(87);     /* ERROR_INVALID_PARAMETER */
    Waiter me = {AWAKE, 0, 0, all != 0, 1, n, objects, 0};
    for (uint32_t i = 0; i < n; i++)
        if (!(objects[i] = object_of(handles[i]))) return failed(6);        /* ERROR_INVALID_HANDLE */
    for (uint32_t i = 0; i < n; i++) {
        __atomic_fetch_add(&objects[i]->refs, 1, __ATOMIC_RELAXED);
        if (objects[i]->type == mutex_type) me.direct = 0;                  /* belongs to a thread */
    }
    lock();
    uint32_t result = try_all(objects, n, me.all);
    if (result != NOT_YET || !timeout) {
        unlock();
    } else {
        Waiter *self = &me;
        for (uint32_t i = 0; i < n; i++) add_waiter(&objects[i]->first, &self);
        unlock();
        COUNT(waits);
        if (on_main()) help_helper();
        uint64_t start = ticks();
        result = sleep_until_granted(&me, start, timeout);
        uint64_t second = ticks_per_second(), took = ticks() - start;
        int us = took / (second / 1000000), typical = READ(&objects[0]->typical);
        if (us > 4000) us = 4000;
        WRITE(&objects[0]->typical, typical + (us - typical) / 4);
        wait_times()[0] += took * 1000 / (second / 1000000);
    }
    for (uint32_t i = 0; i < n; i++)
        if (__atomic_fetch_sub(&objects[i]->refs, 1, __ATOMIC_ACQ_REL) == 1)
            ((void (*)(Object *))objects[i]->type[1])(objects[i]);
    return result;
}

/* In place of k_signal_locked: change(), a std::function, signals the object. */
void signal_object(Object *o, void *const *change)
{
    void *const *const *function = change[4];
    lock();
    ((void (*)(void *))(*function)[6])((void *)function);
    Waiter *granted = grant(o);
    unlock();
    wake(granted);
}

int set_event(uint64_t handle)
{
    Object *o = object_of(handle);
    if (!o || o->type != event_type) {
        failed(6);
        return 0;
    }
    lock();
    o->set = 1;
    Waiter *granted = grant(o);
    unlock();
    wake(granted);
    return 1;
}

void reset_event(Cpu *cpu)
{
    Object *o = object_of(cpu->rcx);
    cpu->rsp += 8;
    cpu->rax = o && o->type == event_type;
    if (!cpu->rax) {
        failed(6);
        return;
    }
    lock();
    o->set = 0;
    unlock();
}

void release_semaphore(Cpu *cpu)
{
    Object *o = object_of(cpu->rcx);
    int more = cpu->rdx, *before = (int *)cpu->r8;
    cpu->rsp += 8;
    cpu->rax = 0;
    if (!o || o->type != semaphore_type) {
        failed(6);
        return;
    }
    lock();
    int count = o->count;
    if (before) *before = count;
    if (count + more > o->most) {
        unlock();
        failed(298);                        /* ERROR_TOO_MANY_POSTS */
        return;
    }
    o->count = count + more;
    Waiter *granted = grant(o);
    unlock();
    wake(granted);
    cpu->rax = 1;
}

__attribute__((noinline)) static Lock *new_lock(CriticalSection *section)
{
    Lock *lock = operator_new(sizeof *lock), *other = 0;
    lock->state = lock->depth = 0;
    lock->owner = 0;
    if (__atomic_compare_exchange_n(&section->lock, &other, lock, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE))
        return lock;
    operator_delete(lock, sizeof *lock);
    return other;
}

__attribute__((noinline)) static void wait_for_lock(int *state)
{
    uint64_t second = ticks_per_second(), start = ticks(), until = start + second / 50000;
    COUNT(contended);
    for (;;) {                              /* 20 us: the owner is hardly ever longer */
        int old = watch(state, 1);
        if (!old && __atomic_compare_exchange_n(state, &old, 1, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED)) break;
        if (ticks() > until) {
            while (__atomic_exchange_n(state, 2, __ATOMIC_ACQUIRE)) futex(state, 0, 2, 0);
            break;
        }
    }
    wait_times()[6] += (ticks() - start) * 1000 / (second / 1000000);
}

void enter_critical_section(Cpu *cpu)
{
    CriticalSection *section = (CriticalSection *)cpu->rcx;
    Lock *lock = ACQUIRE(&section->lock);
    if (!lock) lock = new_lock(section);
    uint64_t self = pthread_self();
    cpu->rsp += 8;
    if (READ(&lock->owner) == self) {
        lock->depth++;
    } else {
        int free = 0;
        if (!__atomic_compare_exchange_n(&lock->state, &free, 1, 0, __ATOMIC_ACQUIRE, __ATOMIC_RELAXED))
            wait_for_lock(&lock->state);
        WRITE(&lock->owner, self);
        lock->depth = 1;
    }
    uint32_t id = THREAD_ID(cpu);
    section->owning_thread = id ? id : (uint32_t)gettid();
    section->recursion++;
    section->lock_count++;
}

void leave_critical_section(Cpu *cpu)
{
    CriticalSection *section = (CriticalSection *)cpu->rcx;
    Lock *lock = ACQUIRE(&section->lock);
    if (!lock) lock = new_lock(section);
    cpu->rsp += 8;
    section->lock_count--;
    if (!--section->recursion) section->owning_thread = 0;
    if (--lock->depth) return;
    WRITE(&lock->owner, 0);
    if (__atomic_exchange_n(&lock->state, 0, __ATOMIC_RELEASE) == 2) futex(&lock->state, 1, 1, 0);
}

/* sn_native_spinlock: the game's own lock, a byte at 8 that is 1 while it is held. The game frees
 * it with a plain write, so nobody can be woken for it. */
void spin_lock(Cpu *cpu)
{
    static const Time pause = {0, 50000};
    int *state = (int *)(cpu->rcx + 8);
    uint64_t start = 0, step = ticks_per_second() / 20000;                  /* 50 us */
    cpu->rax = 0;
    cpu->rsp += 8;
    while (__atomic_fetch_or(state, 1, __ATOMIC_ACQ_REL) & 1) {
        if (!start) start = ticks();
        for (int value; (value = READ(state)) & 1;) {
            uint64_t took = ticks() - start;
            if (took < step) watch(state, value);
            else if (took < 10 * step) sched_yield();
            else nanosleep(&pause, 0);      /* its owner may not have a core */
        }
    }
}
