/*
 * Where the new code and its variables go in libsekiro.so, and the addresses it uses there.
 * The code replaces the bodies of startup::show_message and startup::(anonymous)::draw, which
 * only return since v0.3. The variables go after .bss, in memory scripts/pacing.py adds to the
 * last segment.
 */
SECTIONS {
    . = 0x11b0d264;
    .cave2 : { *screen.c.o(.text*) *screen.c.o(.rodata*) *boost.c.o(.text*) *boost.c.o(.rodata*) }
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
sn_cores_placed = 0x1235d938;
span_frame = 0x123453e8;
hot_start = 0x9e102c4;
hot_end = 0xa81a000;

limiter_return = 0xa536fcc;
menu_return = 0x11b0a740;
native_call_return = 0x9e3251c;
state_call_return = 0x9e325e0;
state_jump_return = 0x9ee2e38;
span_return = 0x11a4c8c0;
