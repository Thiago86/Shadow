/*
 * Reuse of Vulkan command buffers in libsekiro.so (see scripts/pacing.py).
 *
 * The engine records each render pass (about 100 a frame) into a secondary command buffer. It
 * kept them in one pool per command list, so a list with one pass could hold 98 buffers while
 * another had to create them. The total climbed to its limit of 6000, and from then on about 60
 * buffers were destroyed and 60 created in every frame, each with its own GPU memory mappings.
 *
 * Here every buffer has a pool of its own and goes back to one shared list when the GPU is done
 * with it, so any thread can take any free buffer and a new one is made only when none is free.
 */
#include <stdint.h>

extern int pthread_mutex_lock(void *mutex);
extern int pthread_mutex_unlock(void *mutex);
extern void sn_log(const char *format, ...);
extern uint64_t gxn_completed(void);        /* the last submission the GPU finished */

/* variables of libsekiro.so, placed by pacing.ld */
extern struct { char pad[32]; uint32_t queue_family; } vkc_core;
extern int (*p_vkCreateCommandPool)(void *, const void *, const void *, uint64_t *);
extern void (*p_vkDestroyCommandPool)(void *, uint64_t, const void *);
extern int (*p_vkResetCommandPool)(void *, uint64_t, uint32_t);
extern int (*p_vkAllocateCommandBuffers)(void *, const void *, void **);
extern uint64_t g_cbs_allocated, g_cbs_peak, g_pool_resets;   /* the engine's log prints them */
extern uint32_t g_n_pools;

typedef struct {
    int32_t sType; const void *pNext; uint64_t pool; uint32_t level, count;
} AllocateInfo;
typedef struct { int32_t sType; const void *pNext; uint32_t flags, family; } PoolInfo;

#define MOST 8192                           /* buffers; the busiest log needs under 1600 */
#define SLOTS (2 * MOST)

typedef struct { void *buffer; uint64_t pool; } Buffer;
typedef struct { Buffer b; uint64_t serial; } Used;

static uint64_t mutex[5];                   /* pthread_mutex_t, all zero is a normal mutex */
static Buffer ready[MOST];                  /* free now, the last one used is taken first */
static Used used[MOST];                     /* a ring, in the order the lists were released */
static Buffer pools[SLOTS];                 /* hash table: the pool of each buffer */
static uint32_t n_ready, first_used, n_used, n_made;

static Buffer *find(void *buffer)
{
    uint32_t at = (uint32_t)(((uint64_t)buffer >> 4) * 0x9e3779b97f4a7c15u >> 40) % SLOTS;
    while (pools[at].buffer && pools[at].buffer != buffer) at = (at + 1) % SLOTS;
    return &pools[at];
}

/* Called by Encoder::begin_segment instead of vkAllocateCommandBuffers. */
int take_buffer(void *device, const AllocateInfo *info, void **out)
{
    pthread_mutex_lock(mutex);
    if (!n_ready && n_used) {
        pthread_mutex_unlock(mutex);
        uint64_t done = gxn_completed();
        pthread_mutex_lock(mutex);
        while (n_used && used[first_used].serial <= done) {
            ready[n_ready++] = used[first_used].b;
            first_used = (first_used + 1) % MOST;
            n_used--;
        }
    }
    if (n_ready) {
        Buffer b = ready[--n_ready];
        g_pool_resets++;
        pthread_mutex_unlock(mutex);
        p_vkResetCommandPool(device, b.pool, 0);
        *out = b.buffer;
        return 0;
    }
    int room = n_made < MOST;
    n_made += room;
    pthread_mutex_unlock(mutex);
    if (!room) {
        sn_log("command buffers: more than %d in use", MOST);
        return -1;
    }

    PoolInfo pool_info = { 39, 0, 1 /* transient, as the engine's */, vkc_core.queue_family };
    AllocateInfo mine = *info;
    mine.pool = 0;
    int result = p_vkCreateCommandPool(device, &pool_info, 0, &mine.pool);
    if (!result) {
        result = p_vkAllocateCommandBuffers(device, &mine, out);
        if (result) p_vkDestroyCommandPool(device, mine.pool, 0);
    }
    pthread_mutex_lock(mutex);
    if (result) {
        n_made--;
    } else {
        *find(*out) = (Buffer){ *out, mine.pool };
        g_n_pools++;
        g_cbs_allocated++;
        g_cbs_peak = n_made;
    }
    pthread_mutex_unlock(mutex);
    return result;
}

/* Called by release_list instead of list_pool_release: the buffers of a list that is done with
 * can be used again once the GPU has finished submission `serial`. */
void give_buffers(uint64_t pool, uint64_t serial, void ***buffers)
{
    pthread_mutex_lock(mutex);
    for (void **at = buffers[0]; at != buffers[1]; at++) {
        Buffer *b = find(*at);
        if (!b->buffer) continue;           /* not one of ours */
        used[(first_used + n_used) % MOST] = (Used){ *b, serial };
        n_used++;
    }
    pthread_mutex_unlock(mutex);
}
