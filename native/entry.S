// Entry points that patched instructions of libsekiro.so branch to (see scripts/pacing.py).

    .text
    .global present_entry, create_device_entry, limiter_entry, menu_tail_entry
    .global wait_entry, capabilities_entry
    .global native_call_entry, state_call_entry, state_jump_entry, span_entry

// in place of "blr x8" in dxgi::Present: x0 queue, x1 VkPresentInfoKHR*, x8 vkQueuePresentKHR
present_entry:
    mov     x2, x8
    b       present

// in place of "blr x8" in vkc::init: the arguments of vkCreateDevice, x8 the function
create_device_entry:
    mov     x4, x8
    b       create_device

// in place of "b.ne" in sn_fps_limit, after "cmp w9, w10": w9 is the game's frame step, w10 1/60.
// Replace the step when it is the game's 1/60 or the value written here before.
limiter_entry:
    b.eq    1f
    adrp    x11, limiter_written
    ldr     w11, [x11, :lo12:limiter_written]
    cmp     w9, w11
    b.ne    2f
1:  adrp    x11, sn_fps_target
    ldr     w9, [x11, :lo12:sn_fps_target]
    adrp    x11, limiter_written
    str     w9, [x11, :lo12:limiter_written]
    str     w9, [x8, #0x18]
2:  b       limiter_return

// in place of the menu's branch to its shared "bl sn_log"
menu_tail_entry:
    bl      cap_changed
    b       menu_return

// in place of "bl d3d::immediate_lock" at the start of dxgi::Present: x19 the swap chain
wait_entry:
    stp     x29, x30, [sp, #-16]!
    mov     x0, x19
    bl      wait_for_window
    ldp     x29, x30, [sp], #16
    b       immediate_lock

// in place of "blr x8" in create_vk_swapchain: the function's own arguments, x8 the function
capabilities_entry:
    mov     x3, x8
    mov     x4, x19
    b       surface_capabilities

// Every place that calls a virtual function remembers the last target it called. A call to
// another one looked it up and wrote it down, and with seven threads drawing different objects
// each write took the memory line away from the others. Now one miss in eight is written down.
    .macro remember value, spare, back
    ldr     \spare, [x2]
    cbz     \spare, 1f
    mrs     \spare, cntvct_el0
    tst     \spare, #7
    b.ne    2f
1:  stlr    \value, [x2]
2:  b       \back
    .endm

// in place of "stlr x20, [x2]" and "stlr x8, [x2]" in sn_icall_nat_miss and sn_icall_miss
native_call_entry:
    remember x20, x8, native_call_return
state_call_entry:
    remember x8, x9, state_call_return
state_jump_entry:
    remember x8, x9, state_jump_return

// in place of the first instruction of sn_pass_span, which has the GPU note the time before and
// after each of the 60 or so render passes of a frame, for the log. The GPU finishes one pass
// before it can note the time, so now this is done in one frame of every few.
span_entry:
    adrp    x9, span_frame
    ldr     w9, [x9, :lo12:span_frame]
    cbnz    w9, 1f
    stp     x29, x30, [sp, #-0x20]!
    b       span_return
1:  ret
