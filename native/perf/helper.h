/* Wakes threads for the game's main thread (main_wakes in native/sync.c), on a slow core. Between
 * two of them the core sleeps; after 30 ms without any, which is a pause or loading, the thread
 * does. Never returns. */
static void wake_for_main(volatile Shared *shared)
{
    Shared *s = (Shared *)shared;
    uint64_t idle = ticks_per_second() * 3 / 100, last = ticks();
    uint32_t done = __atomic_load_n(&s->pushed, __ATOMIC_ACQUIRE);
    __atomic_store_n(&s->woken, done, __ATOMIC_RELEASE);
    __atomic_store_n(&s->helper, HELPER_AWAKE, __ATOMIC_SEQ_CST);
    for (;;) {
        uint32_t pushed = watch((int *)&s->pushed, done);
        if (pushed != done) {
            do {
                int *at = __atomic_load_n(&s->to_wake[done % 16], __ATOMIC_RELAXED);
                syscall(FUTEX, at, 1 | 128, 1, (void *)0, (void *)0, 0);
                __atomic_store_n(&s->woken, ++done, __ATOMIC_RELEASE);
            } while (done != pushed);
            last = ticks();
        } else if (ticks() - last > idle) {
            __atomic_store_n(&s->helper, HELPER_ASLEEP, __ATOMIC_SEQ_CST);
            if (__atomic_load_n(&s->pushed, __ATOMIC_SEQ_CST) == done)
                while (__atomic_load_n(&s->helper, __ATOMIC_ACQUIRE) == HELPER_ASLEEP)
                    syscall(FUTEX, &s->helper, 0 | 128, HELPER_ASLEEP, (void *)0, (void *)0, 0);
            __atomic_store_n(&s->helper, HELPER_AWAKE, __ATOMIC_SEQ_CST);
            last = ticks();
        }
    }
}
