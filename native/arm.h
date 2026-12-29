/* Time and waiting on 64-bit ARM. */
#ifndef FUTEX
#define FUTEX 98                            /* the system call */
#endif

#ifdef __aarch64__                          /* scripts/synctest.c has its own */
static inline uint64_t ticks(void)
{
    uint64_t t;
    __asm__ volatile("isb\n\tmrs %0, cntvct_el0" : "=r"(t));
    return t;
}

static inline uint64_t ticks_per_second(void)
{
    uint64_t t;
    __asm__("mrs %0, cntfrq_el0" : "=r"(t));
    return t;
}

/* The value at `at`. If it is still `old`, first waits in the processor's low-power state for
 * another core to write there; the kernel's timer ends that after 0.1 ms at the latest. */
static inline int watch(int *at, int old)
{
    int value;
    __asm__ volatile("ldaxr %w0, %1\n\tcmp %w0, %w2\n\tb.ne 1f\n\twfe\n\tldapr %w0, %1\n1:"
                     : "=&r"(value) : "Q"(*at), "r"(old) : "cc", "memory");
    return value;
}
#endif
