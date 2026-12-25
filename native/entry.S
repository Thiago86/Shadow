// Entry points that patched instructions of libsekiro.so branch to (see scripts/pacing.py).

    .text
    .global present_entry, create_device_entry, limiter_entry, menu_tail_entry
    .global wait_entry, capabilities_entry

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
