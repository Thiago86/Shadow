/*
 * Making the processor's work cheaper, for phones where it is the limit (see scripts/pacing.py).
 *
 * - The translated game is 250 MB of code, and the functions it uses most take 10 MB. In normal
 *   4 KB pages that is far more than the processor can keep addresses for, so it keeps looking
 *   them up. Here they move to 2 MB pages, as do the two tables used to call functions.
 * - Phones with several equally fast cores (four in a Snapdragon 7s Gen 2) reserved two of them
 *   for the main thread, which can only use one. The other one now also works for the rest.
 */
#include <stdint.h>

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
extern int snprintf(char *to, unsigned long size, const char *format, ...);
extern void sn_log(const char *format, ...);

extern void sn_place_main_thread(void);
extern uint64_t sn_other_cores[];           /* cores for everything but main and render worker */
extern uint8_t sn_cores_placed;
extern char hot_start[], hot_end[];         /* the busiest functions, one after the other */

/* Always at 0x12361000 (pacing.ld), where native/perf/perf.c reads it. */
__attribute__((section(".bss.first"))) int main_thread;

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
    int moved = !mprotect(copy, size, READ | EXEC)
            && syscall(SYS_MREMAP, copy, size, size, (long)MAYMOVE_FIXED, start) == (long)start;
    if (moved) {
        if (copy > room) munmap(room, copy - room);
        munmap(copy + size, room + HUGE - copy);
    } else {
        munmap(room, size + HUGE);
    }
    sn_log("boost: %d MB of code %s", (int)(size >> 20), moved ? "in large pages" : "left as it was");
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

/* sn_place_main_thread gives the main thread the first two of the fastest cores. */
static void share_core(void)
{
    int fastest = 0, count = 0, second = 0;
    for (int core = 0; core < 64; core++) {
        int value = capacity(core);
        if (value < 0) break;
        if (value > fastest) {
            fastest = value;
            count = 0;
        }
        if (value == fastest && ++count == 2) second = core;
    }
    if (count < 3) return;
    sn_other_cores[0] |= 1ul << second;
    sn_log("boost: %d equally fast cores, core %d also works for the other threads", count, second);
}

/* In place of sn_place_main_thread, called by the game's main thread before the game starts. */
void place_main_thread(void)
{
    sn_place_main_thread();
    main_thread = gettid();
    if (sn_cores_placed) share_core();
    huge_code();
}
