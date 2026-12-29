/*
 * Making the processor's work cheaper, for phones where it is the limit (see scripts/pacing.py).
 *
 * - The translated game is 250 MB of code, and the functions it uses most take 10 MB. In normal
 *   4 KB pages that is far more than the processor can keep addresses for, so it keeps looking
 *   them up. Here they move to 2 MB pages, as do the two tables used to call functions, on
 *   phones whose kernel has such pages.
 * - Phones with several equally fast cores (four in a Snapdragon 7s Gen 2) reserved two of them
 *   for the main thread, which can only use one. Now every thread may use every core, and the
 *   main thread goes first. native/perf/perf.c measures whether that is faster.
 */
#include "shared.h"

#define HUGE 0x200000ul
#define READ 1
#define WRITE 2
#define EXEC 4
#define PRIVATE_ANONYMOUS 0x22
#define FAILED ((char *)-1)
#define MADV_HUGEPAGE 14
#define SYS_MREMAP 216
#define MAYMOVE_FIXED 3

extern char *mmap(void *at, unsigned long size, int protection, int flags, int file, long offset);
extern int munmap(void *at, unsigned long size);
extern int mprotect(void *at, unsigned long size, int protection);
extern int madvise(void *at, unsigned long size, int advice);
extern long syscall(long number, ...);
extern void *memcpy(void *to, const void *from, unsigned long size);
extern int open(const char *path, int flags);
extern long read(int file, void *to, unsigned long size);
extern int close(int file);
extern int gettid(void);
extern long sysconf(int what);
extern int snprintf(char *to, unsigned long size, const char *format, ...);
extern void sn_log(const char *format, ...);

extern void sn_place_main_thread(void);
extern uint64_t sn_other_cores[];           /* cores for everything but main and render worker */
extern uint64_t sn_render_cores[];
extern int sched_setaffinity(int thread, unsigned long size, const void *cores);
extern void *operator_new(unsigned long size);
extern void *memset(void *to, int value, unsigned long size);
extern uint8_t sn_cores_placed;
extern char hot_start[], hot_end[];         /* the busiest functions, one after the other */

__attribute__((section(".bss.first"))) Shared shared;                       /* at SHARED_AT */

extern uint64_t *handle_slots, main_thread_pointer;                         /* sync.c */
extern void *idle_pools;                                                    /* pools.c */
#define HANDLE_SLOTS 8192                   /* bytes */
#define IDLE_POOLS 98304

static char *align(char *at)
{
    return (char *)(((uint64_t)at + HUGE - 1) & -HUGE);
}

/* In place of mmap for the two 16 MB tables that translate a call target to its function. */
void *big_table(void *at, unsigned long size, int protection, int flags, int file, long offset)
{
    char *room = mmap(at, size + HUGE, protection, flags, file, offset);
    if (room == FAILED) return mmap(at, size, protection, flags, file, offset);
    char *table = align(room);
    if (table > room) munmap(room, table - room);
    munmap(table + size, room + HUGE - table);
    madvise(table, size, MADV_HUGEPAGE);
    return table;
}

static void write_code_back(char *start, char *end)
{
    uint64_t kind;
    __asm__("mrs %0, ctr_el0" : "=r"(kind));
    unsigned long data = 4ul << (kind >> 16 & 15), code = 4ul << (kind & 15);
    for (char *at = start; at < end; at += data) __asm__ volatile("dc cvau, %0" :: "r"(at));
    __asm__ volatile("dsb ish");
    for (char *at = start; at < end; at += code) __asm__ volatile("ic ivau, %0" :: "r"(at));
    __asm__ volatile("dsb ish\n\tisb");
}

/* Whether this process has any 2 MB pages, which only some kernels give. */
static int have_huge_pages(void)
{
    static const char name[] = "AnonHugePages:";
    char text[2048];
    int file = open("/proc/self/smaps_rollup", 0);
    if (file < 0) return 0;
    long length = read(file, text, sizeof text), at = 0;
    close(file);
    for (long i = 0; i < length; i++) {
        at = text[i] == name[at] ? at + 1 : text[i] == name[0];
        if (at < (long)sizeof name - 1) continue;
        while (++i < length && text[i] != '\n')
            if (text[i] >= '1' && text[i] <= '9') return 1;
        return 0;
    }
    return 0;
}

/* Copies the busiest code to 2 MB pages and puts the copy in its place. The kernel swaps them in
 * one step, so other threads may be running it. If anything is refused, the original stays. */
static void huge_code(void)
{
    char *start = (char *)((uint64_t)hot_start & -HUGE), *end = align(hot_end);
    unsigned long size = end - start;
    char *room = mmap(0, size + HUGE, READ | WRITE, PRIVATE_ANONYMOUS, -1, 0);
    if (room == FAILED) return;
    char *copy = align(room);
    madvise(copy, size, MADV_HUGEPAGE);
    memcpy(copy, start, size);
    write_code_back(copy, copy + size);
    int moved = have_huge_pages() && !mprotect(copy, size, READ | EXEC)
            && syscall(SYS_MREMAP, copy, size, size, (long)MAYMOVE_FIXED, start) == (long)start;
    if (moved) {
        if (copy > room) munmap(room, copy - room);
        munmap(copy + size, room + HUGE - copy);
    } else {
        munmap(room, size + HUGE);
    }
    sn_log("boost: %d MB of code %s", (int)(size >> 20), moved ? "in large pages" : "left as it was, no large pages");
}

/* How fast a core is, compared to the others (1024 for the fastest); -1 without such a core. */
static int capacity(int core)
{
    char text[64];
    snprintf(text, sizeof text, "/sys/devices/system/cpu/cpu%d/cpu_capacity", core);
    int file = open(text, 0), value = 0;
    if (file < 0) return -1;
    long length = read(file, text, sizeof text);
    close(file);
    for (long i = 0; i < length && text[i] >= '0' && text[i] <= '9'; i++)
        value = value * 10 + text[i] - '0';
    return value;
}

/* sn_place_main_thread gives the main thread the first two of the fastest cores and keeps the
 * other threads off them. With three or more such cores, everyone may use all of them. */
static void share_cores(void)
{
    int fastest = 0;
    uint64_t fast = 0, all = 0;
    for (int core = 0; core < 64; core++) {
        int value = capacity(core);
        if (value < 0) break;
        if (value > fastest) fast = 0;
        if (value >= fastest) {
            fastest = value;
            fast |= 1ul << core;
        }
        all |= 1ul << core;
    }
    if (__builtin_popcountll(fast) < 3) return;
    shared.fast_cores = fast;
    shared.all_cores = all;
    sn_other_cores[0] = all;
    sn_render_cores[0] = fast;
    sched_setaffinity(0, sizeof fast, &fast);
    sn_log("boost: cores %lx for the main thread, %lx for the others", fast, all);
}

/* In place of sysconf where the game asks how many processors the PC has. It starts one thread
 * less than that for drawing and two less for its jobs, and the main thread waits for them all.
 * With four fast cores and four slow ones it had 13, half of them on the slow ones. Each drawing
 * thread's part also makes the GPU save and load the whole picture once more. Now there are as
 * many drawing threads as fast cores. */
long processors(int what)
{
    int fast = __builtin_popcountll(shared.fast_cores), all = __builtin_popcountll(shared.all_cores);
    return fast && fast + 1 < all ? fast + 1 : sysconf(what);
}

/* In place of sn_place_main_thread, called by the game's main thread before the game starts. */
void place_main_thread(void)
{
    char *room = memset(operator_new(HANDLE_SLOTS + IDLE_POOLS), 0, HANDLE_SLOTS + IDLE_POOLS);
    handle_slots = (uint64_t *)room;
    idle_pools = room + HANDLE_SLOTS;
    __asm__("mrs %0, tpidr_el0" : "=r"(main_thread_pointer));
    sn_place_main_thread();
    if (sn_cores_placed) share_cores();
    shared.main_thread = gettid();
    huge_code();
}
