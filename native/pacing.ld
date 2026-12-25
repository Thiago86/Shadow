/*
 * Where the new code and its variables go in libsekiro.so, and the addresses it uses there.
 * The code replaces the body of startup::(anonymous)::draw, which only returns since v0.3,
 * and of startup::(anonymous)::Canvas::text, which only draw called. The variables go after
 * .bss, in memory scripts/pacing.py adds to the last segment.
 */
SECTIONS {
    . = 0x11b0ec18;
    .cave2 : {
        *threads.c.o(.rodata*)
        *threads.c.o(.text.thread_named .text.alive)
    }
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
sn_log = 0x11ad933c;
open = 0x11b3e3d0;
read = 0x11b3e960;
close = 0x11b3e980;
snprintf = 0x11b3ee80;
strtoull = 0x11b3e2a0;
strncmp = 0x11b3eff0;
gettid = 0x11b3e240;
dlopen = 0x11b3e420;

sn_fps_target = 0x1234d6f0;
sn_fps_target_guard = 0x1234d6f8;
sn_fps_cap_applied = 0x1221f3e4;
sn_hint_session = 0x123476d0;
p_vkGetDeviceProcAddr = 0x12348ae8;

limiter_return = 0xa536fcc;
menu_return = 0x11b0a740;
