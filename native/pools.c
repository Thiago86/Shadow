/*
 * Command buffers for the threads that record the drawing, in place of the engine's own pools
 * (see scripts/pacing.py).
 *
 * A command list is recorded into several command buffers, one per render pass and one for what
 * is between two passes: two or three for most lists, a hundred for a few. Each list took a pool
 * of its own and the pool kept all buffers any list had ever needed, so after a minute there were
 * 6000 of them, half a gigabyte, for the 300 in use. At 6000 the engine freed the surplus and
 * made it anew for the next list, 40 times a frame, and each time the driver fetched memory from
 * the kernel. That was a third of all the time of the drawing threads.
 *
 * Now a pool has 4 buffers and a list takes as many pools as it needs. Pools go back to the
 * list's thread they came from if possible, whose lists tend to be of the same size, so the
 * driver has the memory for them already.
 */
#include "shared.h"

#define BUFFERS 4
#define MOST 4096

typedef struct Pool {
    struct Pool *next;                      /* the one the same list used before */
    uint64_t pool;                          /* VkCommandPool */
    int made, used, trimmed;
    void *buffers[BUFFERS];
} Pool;
typedef struct { Pool *pools; void *encoder; } List;                /* the start of gxn::CommandList */
typedef struct { uint64_t serial; void *encoder; Pool *pool; } Idle;
typedef struct { int32_t type; const void *next; uint32_t flags, family; } PoolInfo;
typedef struct { int32_t type; const void *next; uint64_t pool; int32_t level; uint32_t count; } BufferInfo;

extern int pool_lock[];                                             /* std::mutex */
extern int pthread_mutex_lock(void *), pthread_mutex_unlock(void *);
extern void *operator_new(unsigned long size);
extern void operator_delete(void *at, unsigned long size);
extern uint64_t gxn_completed(void);                                /* the last frame the GPU finished */
extern void *gxn_dev(void);
extern char *vkc_core(void);
extern int (*p_vkCreateCommandPool)(void *, const PoolInfo *, const void *, uint64_t *);
extern int (*p_vkResetCommandPool)(void *, uint64_t, uint32_t);
extern int (*p_vkAllocateCommandBuffers)(void *, const BufferInfo *, void **);
extern uint64_t cbs_allocated;                                      /* for the engine's log */
extern void sn_log(const char *format, ...);

Idle *idle_pools;                           /* MOST of them, from boost.c; the newest last */
static int idle_count, pool_count;
static uint32_t resets, last_resets, last_made;

extern Shared shared;

static Pool *remove_idle(int at)
{
    Pool *pool = idle_pools[at].pool;
    for (idle_count--; at < idle_count; at++) idle_pools[at] = idle_pools[at + 1];
    return pool;
}

__attribute__((noinline)) static void trim_one(uint64_t finished)
{
    Pool *pool = 0;
    pthread_mutex_lock(pool_lock);
    for (int i = 0; i < idle_count && !pool; i++)
        if (idle_pools[i].serial <= finished && !idle_pools[i].pool->trimmed) pool = remove_idle(i);
    pthread_mutex_unlock(pool_lock);
    if (!pool) return;
    p_vkResetCommandPool(gxn_dev(), pool->pool, 1);                 /* RELEASE_RESOURCES */
    pool->trimmed = 1;
    pthread_mutex_lock(pool_lock);
    for (int i = idle_count++; i > 0; i--) idle_pools[i] = idle_pools[i - 1];
    idle_pools[0] = (Idle){0, 0, pool};
    pthread_mutex_unlock(pool_lock);
}

static Pool *take_pool(void *encoder)
{
    uint64_t finished = gxn_completed();
    if (shared.pools_to_trim > 0) {
        shared.pools_to_trim--;
        trim_one(finished);
    }
    pthread_mutex_lock(pool_lock);
    int found = -1;
    for (int i = idle_count; i-- > 0;) {
        if (idle_pools[i].serial > finished) continue;
        if (found < 0) found = i;
        if (idle_pools[i].encoder != encoder) continue;
        found = i;
        break;
    }
    Pool *pool = found < 0 ? 0 : remove_idle(found);
    pthread_mutex_unlock(pool_lock);
    void *device = gxn_dev();
    if (pool) {
        p_vkResetCommandPool(device, pool->pool, 0);
        __atomic_fetch_add(&resets, 1, __ATOMIC_RELAXED);
    } else {
        PoolInfo info = {39, 0, 1, *(uint32_t *)(vkc_core() + 0x20)};       /* TRANSIENT */
        pool = operator_new(sizeof *pool);
        pool->made = 0;
        int error = p_vkCreateCommandPool(device, &info, 0, &pool->pool);
        if (error) {
            sn_log("gxn: no command pool (%d)", error);
            operator_delete(pool, sizeof *pool);
            return 0;
        }
        __atomic_fetch_add(&pool_count, 1, __ATOMIC_RELAXED);
    }
    pool->used = pool->trimmed = 0;
    return pool;
}

/* In place of vkAllocateCommandBuffers in gxn::Encoder::begin_segment. */
int segment_buffer(List *list, void **buffer)
{
    Pool *pool = list->pools;
    if (!pool || pool->used == BUFFERS) {
        Pool *more = take_pool(list->encoder);
        if (!more) return -1;
        more->next = pool;
        list->pools = pool = more;
    }
    if (pool->used == pool->made) {
        BufferInfo info = {40, 0, pool->pool, 1, 1};                        /* SECONDARY */
        int error = p_vkAllocateCommandBuffers(gxn_dev(), &info, &pool->buffers[pool->made]);
        if (error) return error;
        pool->made++;
        __atomic_fetch_add(&cbs_allocated, 1, __ATOMIC_RELAXED);
    }
    *buffer = pool->buffers[pool->used++];
    return 0;
}

/* In place of gxn::list_pool_release: the GPU is done with the list after frame `serial`. */
void give_back(Pool *pool, uint64_t serial, void *buffers, void *encoder)
{
    (void)buffers;
    pthread_mutex_lock(pool_lock);
    while (pool && idle_count < MOST) {
        Pool *next = pool->next;
        idle_pools[idle_count++] = (Idle){serial, encoder, pool};
        pool = next;
    }
    pthread_mutex_unlock(pool_lock);
}

/* In place of gxn::cb_report, every 600 frames. */
void report_pools(void)
{
    uint32_t made = cbs_allocated, reset = resets;
    sn_log("gxn: command buffers: %u in %d pools, %d of them idle; in 600 frames %u made, %u pools used again",
           made, pool_count, idle_count, made - last_made, reset - last_resets);
    last_made = made;
    last_resets = reset;
}
