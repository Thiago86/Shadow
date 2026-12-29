/*
 * Where the new code and its variables go in libsekiro.so, and the addresses it uses there.
 * The code replaces functions of the engine that are not used any more: startup::show_message and
 * startup::(anonymous)::draw, which only return since v0.3, and the functions that native/sync.c
 * and native/pools.c have new versions of. The variables go after .bss, in memory
 * scripts/pacing.py adds to the last segment.
 */
SECTIONS {
    . = 0x9e156f0;      /* EnterCriticalSection */
    .enter : { *sync.c.o(.text.enter_critical_section .text.leave_critical_section .text.new_lock) }
    . = 0x9e171ac;      /* LeaveCriticalSection */
    .leave : { *sync.c.o(.text.reset_event) }
    . = 0x9e47b94;      /* wait_objects */
    .wait : { *sync.c.o(.text.wait_objects .text.try_all .text.grant .text.lock .text.remove_waiter) }
    . = 0x9eb5358;      /* sn_native_spinlock */
    .spin : { *sync.c.o(.text.find) }
    . = 0x9eec640;      /* ResetEvent */
    .reset : { *sync.c.o(.text.spin_lock) }
    . = 0x9fec228;      /* SetEvent */
    .set : { *sync.c.o(.text.set_event .text.signal_object) }
    . = 0xa0ab79c;      /* k_signal_locked */
    .signal : { *sync.c.o(.text.wake .text.failed) }
    . = 0xa168f18;      /* ReleaseSemaphore */
    .release : { *sync.c.o(.text.release_semaphore) }
    . = 0x11ac4bcc;     /* gxn::list_pool_acquire */
    .acquire : { *pools.c.o(.text.segment_buffer .text.give_back .text.report_pools) }
    . = 0x11ac4f94;     /* gxn::cb_report */
    .trim : { *pools.c.o(.text*) *pools.c.o(.rodata*) }
    . = 0x11b0d268;
    .cave2 : { *screen.c.o(.text*) *screen.c.o(.rodata*) *boost.c.o(.text*) *boost.c.o(.rodata*) *sync.c.o(.text*) *sync.c.o(.rodata*) }
    . = 0x11b0df10;
    .cave : { *entry.S.o(.text*) *(.text*) *(.rodata*) }
    . = 0x12361000;
    .state (NOLOAD) : { *(.bss.first) *(.bss*) *(COMMON) }
    /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) *(.llvm_addrsig) }
}

clock_gettime = 0x11b3e310;
dlsym = 0x11b3e430;
memcpy = 0x11b3e1e0;
memset = 0x11b3e1b0;
usleep = 0x11b3ea70;
mmap = 0x11b3e5d0;
munmap = 0x11b3e5e0;
mprotect = 0x11b3e600;
madvise = 0x11b3e9e0;
syscall = 0x11b3ea50;
sysconf = 0x11b3e5f0;
open = 0x11b3e3d0;
read = 0x11b3e960;
close = 0x11b3e980;
gettid = 0x11b3e240;
snprintf = 0x11b3ee80;
sn_log = 0x11ad933c;
immediate_lock = 0xa2cbe30;
frame_sleep = 0x11aa12d0;                   /* dxgi::blocked_ns, only the sleep since v0.35 */

sn_fps_target = 0x1234d6f0;
sn_fps_target_guard = 0x1234d6f8;
sn_fps_cap_applied = 0x1221f3e4;
sn_hint_session = 0x123476d0;
p_vkGetDeviceProcAddr = 0x12348ae8;
g_native_window = 0x1235eda8;
sn_place_main_thread = 0x11adf51c;
sn_other_cores = 0x1235d838;
sn_render_cores = 0x1235d8b8;
sn_cores_placed = 0x1235d938;
sched_setaffinity = 0x11b3e700;
span_frame = 0x123453e8;
hot_start = 0x9e102c4;
hot_end = 0xa81a000;

limiter_return = 0xa536fcc;
menu_return = 0x11b0a740;
native_call_return = 0x9e3251c;
state_call_return = 0x9e325e0;
state_jump_return = 0x9ee2e38;
span_return = 0x11a4c8c0;

/* native/sync.c */
kernel_lock = 0x1235de40;
handle_lock = 0x1235ddfc;
handle_root = 0x1235de30;
event_type = 0x12212628;
semaphore_type = 0x122126e0;
mutex_type = 0x12212798;
sn_thread_self = 0x9fa77c0;
k_thread_obj = 0x11af40c4;
add_waiter = 0xa69fd6c;
wait_times_tls = 0x12218278;
operator_new = 0x11b3e054;
operator_delete = 0xa44bd68;
pthread_self = 0x11b3e4c0;
pthread_mutex_lock = 0x11b3ec00;
pthread_mutex_trylock = 0x11b3ef40;
pthread_mutex_unlock = 0x11b3ec10;
sched_yield = 0x11b3e4f0;
nanosleep = 0x11b3e620;
forget_return = 0xa41e140;

/* native/pools.c */
pool_lock = 0x123496b0;
gxn_completed = 0xa229620;
gxn_dev = 0xa2ee770;
vkc_core = 0xa2018f4;
p_vkCreateCommandPool = 0x12348b70;
p_vkResetCommandPool = 0x12348b80;
p_vkAllocateCommandBuffers = 0x12348b88;
cbs_allocated = 0x12349638;
segment_ready = 0x9f8c430;
segment_failed = 0x9f8c478;
