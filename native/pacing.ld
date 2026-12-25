/*
 * Where the new code and its variables go in libsekiro.so, and the addresses it uses there.
 * The code replaces the bodies of startup::show_message and startup::(anonymous)::draw, which
 * only return since v0.3. The variables go after .bss, in memory scripts/pacing.py adds to the
 * last segment.
 */
SECTIONS {
    . = 0x11b0d264;
    .cave2 : { *cmdbuf.c.o(.text*) *cmdbuf.c.o(.rodata*) }
    . = 0x11b0df10;
    .cave : { *entry.S.o(.text*) *(.text*) *(.rodata*) }
    . = 0x12361000;
    .state (NOLOAD) : { *(.bss*) *(COMMON) }
    /DISCARD/ : { *(.eh_frame*) *(.comment) *(.note*) *(.llvm_addrsig) }
}

clock_gettime = 0x11b3e310;
dlsym = 0x11b3e430;
memcpy = 0x11b3e1e0;
memset = 0x11b3e1b0;
pthread_mutex_lock = 0x11b3ec00;
pthread_mutex_unlock = 0x11b3ec10;
sn_log = 0x11ad933c;
gxn_completed = 0xa229620;
frame_sleep = 0x11aa12d0;                   /* dxgi::blocked_ns, only the sleep since v0.35 */

sn_fps_target = 0x1234d6f0;
sn_fps_target_guard = 0x1234d6f8;
sn_fps_cap_applied = 0x1221f3e4;
sn_hint_session = 0x123476d0;
p_vkGetDeviceProcAddr = 0x12348ae8;
p_vkCreateCommandPool = 0x12348b70;
p_vkDestroyCommandPool = 0x12348b78;
p_vkResetCommandPool = 0x12348b80;
p_vkAllocateCommandBuffers = 0x12348b88;
vkc_core = 0x1221ef98;
g_n_pools = 0x12349610;
g_cbs_allocated = 0x12349638;
g_pool_resets = 0x123497a0;
g_cbs_peak = 0x123497b8;

limiter_return = 0xa536fcc;
menu_return = 0x11b0a740;
