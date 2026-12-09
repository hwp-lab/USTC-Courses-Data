//物理页分配
#include "types.h"
#include "riscv.h"
#include "spinlock.h"
#include "memlayout.h"
#include "defs.h"
#include "param.h"
#include "log.h"

// Frees physical memory between the end of the kernel and PHYSTOP, and
// hands out 4096-byte pages.

extern char end[]; // provided by kernel.ld

struct run {
    struct run *next;
};
static struct {
    struct spinlock lock;
    struct run *freelist;
} kmem; //Kernel Memory

#if COW_ALLOC
static struct spinlock ref_lock;    //Reference Count Spinlock
static int ref_cnt[PHYSTOP / PGSIZE];   //Reference Count Array指向同一物理页的页表项数量

static inline uint64 pa_idx(void *pa) { // 将物理地址->引用计数数组的索引
    return (uint64)pa / PGSIZE;
}

// TODO: [COW] Record one additional owner of this physical page.
    // Concurrent fork/exit paths must not race with this metadata update.
void kaddref(void *pa) {    //增加物理页引用数
    if ((uint64)pa < (uint64)end || (uint64)pa >= PHYSTOP)
        return;

    acquire(&ref_lock);
    ref_cnt[pa_idx(pa)]++;
    release(&ref_lock);
}

// TODO: [COW] Return how many address-space mappings still own this page.
    // The COW fault path uses this to decide whether copying is necessary.
int kgetref(void *pa) { //获得引用数
    if ((uint64)pa < (uint64)end || (uint64)pa >= PHYSTOP)
        return 0;

    int count;
    acquire(&ref_lock);
    count = ref_cnt[pa_idx(pa)];
    release(&ref_lock);
    return count;
}
#else   // Stubs when COW is disabled.
void kaddref(void *pa) { (void)pa; }
int kgetref(void *pa) { (void)pa; return 1; }
#endif

// TODO: [COW] Release one owner of this physical page.
    // A page that is still shared must not be returned to the freelist. Only
    // the last release should continue to the normal free path below.
void kfree(void *pa) {
    uint64 a = (uint64)pa;
    if ((a % PGSIZE) != 0) {
        panic("kfree: not aligned");
    }
    if (a < (uint64)end || a >= PHYSTOP) {
        panic("kfree: bad pa");
    }
#if COW_ALLOC
    acquire(&ref_lock);
    if (ref_cnt[pa_idx(pa)] > 0) {
        ref_cnt[pa_idx(pa)]--;
    }
    
    int remaining = ref_cnt[pa_idx(pa)];
    release(&ref_lock);

    if (remaining > 0) {    //还有其他进程在用，不释放物理内存
        return;
    }
#endif

    memset(pa, 1, PGSIZE);  //全部填充1来捕捉悬空指针
    struct run *r = (struct run *)pa;   //把物理页转换成链表的一个节点

    acquire(&kmem.lock);
    r->next = kmem.freelist;
    kmem.freelist = r;
    release(&kmem.lock);
}

void kinit(void) {
    initlock(&kmem.lock, "kmem");   //全局内存锁 kmem.lock 赋初值
    kmem.freelist = 0;

#if COW_ALLOC
    initlock(&ref_lock, "ref"); //初始化计数专用锁
    for (int i = 0; i < PHYSTOP / PGSIZE; i++) {
        ref_cnt[i] = 0;
    }
#endif
    uint64 p = PGROUNDUP((uint64)end);  //可分配内存起点
    for (; p + PGSIZE <= PHYSTOP; p += PGSIZE) {    //填充空闲列表
        kfree((void *)p);
    }
}

void *kalloc(void) {    //空闲列表中取出一页物理内存 void*万能指针
    acquire(&kmem.lock);
    struct run *r = kmem.freelist;
    if (r) {
        kmem.freelist = r->next;
    }
    release(&kmem.lock);

    if (r) {    //初始化填充
        memset((void *)r, 5, PGSIZE);
#if COW_ALLOC   //初始化 COW 状态
        acquire(&ref_lock);
        ref_cnt[pa_idx(r)] = 1;
        release(&ref_lock);
#endif
        LOG_DEBUG("Allocated physical page at %p", r); // [埋点]
    } 
    else {  //r为空，物理内存耗尽
        LOG_ERROR("kalloc out of memory!");
    }
    return r;
}

int kfreepage_count(void) { //空闲物理页总数
    int n = 0;

    acquire(&kmem.lock);    //上锁，避免计数时列表改变
    for (struct run *r = kmem.freelist; r != 0; r = r->next) {
        n++;
    }
    release(&kmem.lock);

    return n;
}

int ktotalpage_count(void) {    //初始化时，理论可以使用的物理内存页数
    uint64 first = PGROUNDUP((uint64)end);
    return (int)((PHYSTOP - first) / PGSIZE);
}
