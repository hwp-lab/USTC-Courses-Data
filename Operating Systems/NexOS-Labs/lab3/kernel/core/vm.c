//Virtual Memory
#include "types.h"
#include "riscv.h"
#include "memlayout.h"
#include "defs.h"
#include "proc.h"
#include "param.h"

// Kernel page table (shared by all harts).
pagetable_t kernel_pagetable;

extern char etext[]; // kernel.ld provides this (end of kernel text).
extern char trampoline[]; // kernel.ld provides this (start of trampoline page).

// Forward declarations (avoid -Werror=implicit-function-declaration).
pte_t *walk(pagetable_t pagetable, uint64 va, int alloc);
int mappages(pagetable_t pagetable, uint64 va, uint64 size, uint64 pa, int perm);
uint64 uvmdealloc(pagetable_t pagetable, uint64 oldsz, uint64 newsz);

static void kvmmap(pagetable_t kpgtbl, uint64 va, uint64 pa, uint64 sz, int perm) {
    // va/pa/size must be page-aligned for mappages().
    if ((va % PGSIZE) || (pa % PGSIZE) || (sz % PGSIZE)) {
        panic("kvmmap: not aligned");
    }
    if (mappages(kpgtbl, va, sz, pa, perm) != 0) {
        panic("kvmmap: mappages");
    }
}

static pagetable_t kvmmake(void) {
    pagetable_t kpgtbl = (pagetable_t)kalloc();
    if (kpgtbl == 0) {
        panic("kvmmake: kalloc");
    }
    memset(kpgtbl, 0, PGSIZE);

    // Devices.
    kvmmap(kpgtbl, UART0, UART0, PGSIZE, PTE_R | PTE_W);
    kvmmap(kpgtbl, PLIC, PLIC, 0x4000000, PTE_R | PTE_W);
    kvmmap(kpgtbl, VIRTIO0, VIRTIO0, PGSIZE, PTE_R | PTE_W);

    // Kernel text is R-X.
    kvmmap(kpgtbl, KERNBASE, KERNBASE, (uint64)etext - KERNBASE, PTE_R | PTE_X);
    // Kernel data and the physical RAM we'll make use of is R-W.
    kvmmap(kpgtbl, (uint64)etext, (uint64)etext, PHYSTOP - (uint64)etext, PTE_R | PTE_W);

    // Trampoline code (mapped at a high virtual address).
    kvmmap(kpgtbl, TRAMPOLINE, (uint64)trampoline, PGSIZE, PTE_R | PTE_X);

    return kpgtbl;
}

void kvminit(void) {
    kernel_pagetable = kvmmake();
}

void kvminithart(void) {
    // Wait for any previous writes to the page-table memory to finish.
    sfence_vma();

    w_satp(MAKE_SATP(kernel_pagetable));

    // Flush stale entries from the TLB.
    sfence_vma();
}

//依据va找到对应页表项PTE，alloc非0时创建需要的页
pte_t *walk(pagetable_t pagetable, uint64 va, int alloc) {  
    if (va >= MAXVA) {  //地址超范围
        panic("walk");
    }

    for (int level = 2; level > 0; level--) {
        pte_t *pte = &pagetable[PX(level, va)]; //PX--64位的va中切出对应level的9位索引
        if (*pte & PTE_V) { //页表项有效
            pagetable = (pagetable_t)PTE2PA(*pte);
        } 
        else {
            if (!alloc) {
                return 0;
            }
            pagetable_t newpt = (pagetable_t)kalloc();  //分配新物理页作下一级页表
            if (newpt == 0) {
                return 0;
            }
            memset(newpt, 0, PGSIZE);   //清空新页表
            *pte = PA2PTE(newpt) | PTE_V;
            pagetable = newpt;  //进入新创建的下级页表
        }
    }
    return &pagetable[PX(0, va)];
}

//查找虚拟地址返回相应物理地址，仅课查找用户页
uint64 walkaddr(pagetable_t pagetable, uint64 va) {
    if (va >= MAXVA) {
        return 0;
    }
    pte_t *pte = walk(pagetable, va, 0);
    if (pte == 0) {
        return 0;
    }
    if ((*pte & PTE_V) == 0) {
        return 0;
    }
    if ((*pte & PTE_U) == 0) {
        return 0;
    }
    return PTE2PA(*pte);
}

// TODO: [Lazy-allocation] Decide whether va is a valid lazy-allocation fault.
    // A valid lazy page should:
    // - belong to the process's logical address space
    // - stay below the reserved top-of-user-space region
    // - not overlap the user stack guard page
    // - not already have a valid mapping
    //
    // Return 1 if the kernel should allocate a zero-filled page for va.
    // Return 0 if the fault should be treated as invalid.
static int should_lazy_alloc(struct proc *p, pagetable_t pagetable, uint64 va) {
    if (p == 0 || pagetable == 0) {
        return 0;
    }
    if (va >= p->sz) {  //virtual address触发缺页异常的地址；尝试访问未申请过的内存
        return 0;
    }
    if (va >= proc_mmap_limit(p) || va >= TRAPFRAME) {  //检查上界
        return 0;
    }
    //guard page在TRAPFRAME下方？
    uint64 stack_base = TRAPFRAME - (USERSTACK + 1) * PGSIZE;
    if (va >= stack_base && va < stack_base + PGSIZE) {
        return 0; 
    }
    
    pte_t *pte = walk(pagetable, va, 0);    //检查页表
    if (pte != 0 && (*pte & PTE_V)) {   // 已经存在有效映射
        return 0;
    }

    return 1;
}

// TODO: [Lazy-allocation] Allocate one physical page for this lazy fault.
    //
    // Requirements:
    // - expose zero-filled memory to user space
    // - map exactly the faulting virtual page
    // - give the mapping user read/write permissions
    // - release any temporary resources on failure
int user_lazy_alloc(struct proc *p, pagetable_t pagetable, uint64 va) {
    uint64 page = PGROUNDDOWN(va);  //向下舍入到最近页边界
    if (!should_lazy_alloc(p, pagetable, page)) {
        return -1;
    }

    char *pa = kalloc();    //分配物理内存页
    if (pa == 0) {
        return -1;
    }
    memset(pa, 0, PGSIZE);  //清零

    if (mappages(pagetable, page, PGSIZE, (uint64)pa, PTE_W | PTE_R | PTE_U) != 0) {
        kfree(pa);
        return -1;
    }

    return 0;   //映射成功
}

// TODO: [Lazy-allocation] Support kernel-side access to untouched lazy pages.
    // walkaddr() succeeds only if the page is already mapped. If it fails,
    // a valid lazy page should be allocated on demand, then walkaddr() should
    // be retried.
extern int lazy_alloc_enabled;
static uint64 lazy_alloc_walkaddr(pagetable_t pagetable, uint64 va, int write) {
    uint64 pa = walkaddr(pagetable, va);
    if (pa != 0) {
        return pa;
    }

    if (lazy_alloc_enabled) {
        struct proc *p = myproc();
        if (p != 0 && pagetable == p->pagetable) {
            if (proc_handle_page_fault(va, write) == 0) {
                return walkaddr(pagetable, va);
            }
        }
    }

    return 0;
}

//在页表中建立虚拟地址和物理地址的映射关系
int mappages(pagetable_t pagetable, 
    uint64 va, uint64 size, 
    uint64 pa, int perm) {  //pa-物理地址
    if ((va % PGSIZE) != 0) {   //PGSIZE 4096 perm-permission位掩码
        panic("mappages: va not aligned");
    }
    if ((size % PGSIZE) != 0) { //长度
        panic("mappages: size not aligned");
    }
    if (size == 0) {
        panic("mappages: size");
    }

    uint64 a = va;  //当前处理的虚拟地址
    uint64 last = va + size - PGSIZE;   //最后一页起始地址
    for (;;) {
        pte_t *pte = walk(pagetable, a, 1); //查找页表项,特定一行
        if (pte == 0) {
            return -1;
        }
        if (*pte & PTE_V) { //已经映射过
            panic("mappages: remap");
        }
        *pte = PA2PTE(pa) | perm | PTE_V;
        if (a == last) {
            break;
        }
        a += PGSIZE;
        pa += PGSIZE;
    }
    return 0;
}

//创建用户页表，失败时返回0
pagetable_t uvmcreate(void) {
    pagetable_t pagetable = (pagetable_t)kalloc();
    if (pagetable == 0) {
        return 0;
    }
    memset(pagetable, 0, PGSIZE);
    return pagetable;
}

//从虚拟地址va开始，移除npages个页面的映射
void uvmunmap(  //User Virtual Memory Unmap
    pagetable_t pagetable, uint64 va, uint64 npages,int do_free) {
    if ((va % PGSIZE) != 0) {
        panic("uvmunmap: not aligned");
    }

    for (uint64 a = va; a < va + npages * PGSIZE; a += PGSIZE) {
        pte_t *pte = walk(pagetable, a, 0);
        if (pte == 0) {
            continue;
        }
        if ((*pte & PTE_V) == 0) {  //存在页表项但没有映射物理地址
            continue;
        }
        if (do_free) {  //释放对应物理内存
            uint64 pa = PTE2PA(*pte);
            kfree((void *)pa);
        }
        *pte = 0;
    }
}

// Allocate PTEs and physical memory to grow a process from oldsz to
// newsz, which need not be page aligned. Returns new size or 0 on error.
uint64 uvmalloc(pagetable_t pagetable, uint64 oldsz, uint64 newsz, int xperm) {
    if (newsz < oldsz) {
        return oldsz;
    }

    uint64 a = PGROUNDUP(oldsz);
    for (; a < newsz; a += PGSIZE) {
        void *mem = kalloc();
        if (mem == 0) {
            uvmdealloc(pagetable, a, oldsz);
            return 0;
        }
        memset(mem, 0, PGSIZE);
        if (mappages(pagetable, a, PGSIZE, (uint64)mem, PTE_R | PTE_U | xperm) != 0) {
            kfree(mem);
            uvmdealloc(pagetable, a, oldsz);
            return 0;
        }
    }
    return newsz;
}

// Deallocate user pages to bring the process size from oldsz to newsz.
// Returns the new process size.
uint64 uvmdealloc(pagetable_t pagetable, uint64 oldsz, uint64 newsz) {  //User Virtual Memory Deallocate
    if (newsz >= oldsz) {
        return oldsz;
    }
    if (PGROUNDUP(newsz) < PGROUNDUP(oldsz)) {  //新老地址对齐后页数变化时才卸载
        uint64 npages = (PGROUNDUP(oldsz) - PGROUNDUP(newsz)) / PGSIZE;
        uvmunmap(pagetable, PGROUNDUP(newsz), npages, 1);
    }
    return newsz;
}

int uvmmapped_pages(pagetable_t pagetable, uint64 sz) {
    int n = 0;

    for (uint64 va = 0; va < sz; va += PGSIZE) {
        pte_t *pte = walk(pagetable, va, 0);
        if (pte != 0 && (*pte & PTE_V) && (*pte & PTE_U)) {
            n++;
        }
    }

    return n;
}

// Recursively free page-table pages.
// All leaf mappings must already have been removed.
static void freewalk(pagetable_t pagetable) {
    for (int i = 0; i < 512; i++) {
        pte_t pte = pagetable[i];
        if ((pte & PTE_V) && (pte & (PTE_R | PTE_W | PTE_X)) == 0) {
            // This PTE points to a lower-level page table.
            uint64 child = PTE2PA(pte);
            freewalk((pagetable_t)child);
            pagetable[i] = 0;
        } else if (pte & PTE_V) {
            panic("freewalk: leaf");
        }
    }
    kfree((void *)pagetable);
}

// Free user memory pages, then free page-table pages.
void uvmfree(pagetable_t pagetable, uint64 sz) {
    if (sz > 0) {
        uvmunmap(pagetable, 0, PGROUNDUP(sz) / PGSIZE, 1);
    }
    freewalk(pagetable);
}

// TODO: [COW] Replace this eager-copy fallback with copy-on-write fork.
        // Preserve parent/child isolation without copying every writable page immediately. Read-only pages and writable pages need different treatment, and shared physical pages need ownership metadata.
// Given a parent process's page table, copy its memory into a child's page table.
// With COW enabled: share physical pages read-only, mark with PTE_COW.
// Without COW: copy both page table and physical memory (original behavior).
// Returns 0 on success, -1 on failure (and frees any allocated pages).
int uvmcopy(    //User Virtual Memory Copy 创建子进程时实现COW
    pagetable_t old, //父进程页表
    pagetable_t new, //子进程页表
    uint64 sz) {    //拷贝范围
    for (uint64 i = 0; i < sz; i += PGSIZE) {
        pte_t *pte = walk(old, i, 0);
        if (pte == 0) {
            continue;
        }
        if ((*pte & PTE_V) == 0) {  //跳过无效页面
            continue;
        }

        uint64 pa = PTE2PA(*pte);   //物理地址
        uint flags = (uint)PTE_FLAGS(*pte); //权限位

#if COW_ALLOC
        if (flags & PTE_W) {    //可写
            *pte = (*pte & ~PTE_W) | PTE_COW;
            flags = PTE_FLAGS(*pte);    //更新本地变量
        }

        kaddref((void *)pa);    //增加引用计数

        if (mappages(new, i, PGSIZE, pa, flags) != 0) { //映射失败
            kfree((void *)pa);
            goto err;
        }
#else   // Eager copy: allocate new page and copy data.
        void *mem = kalloc();
        if (mem == 0) {
            goto err;
        }
        memmove(mem, (void *)pa, PGSIZE);
        if (mappages(new, i, PGSIZE, (uint64)mem, flags) != 0) {
            kfree(mem);
            goto err;
        }
#endif
    }
    return 0;

err:
    uvmunmap(new, 0, PGROUNDUP(sz) / PGSIZE, 1);    //从0开始，释放为子进程创建的所有空间
    return -1;
}

int uvmcopyrange(pagetable_t old, pagetable_t new, uint64 start, uint64 len) {
    if ((start % PGSIZE) != 0 || (len % PGSIZE) != 0) {
        panic("uvmcopyrange: not aligned");
    }

    for (uint64 i = 0; i < len; i += PGSIZE) {
        uint64 va = start + i;
        pte_t *pte = walk(old, va, 0);
        if (pte == 0 || (*pte & PTE_V) == 0) {
            continue;
        }

        uint64 pa = PTE2PA(*pte);
        uint flags = (uint)PTE_FLAGS(*pte);
        void *mem = kalloc();
        if (mem == 0) {
            goto err;
        }
        memmove(mem, (void *)pa, PGSIZE);
        if (mappages(new, va, PGSIZE, (uint64)mem, flags) != 0) {
            kfree(mem);
            goto err;
        }
    }
    return 0;

err:
    uvmunmap(new, start, len / PGSIZE, 1);
    return -1;
}

// Clear user-accessible bit for the PTE at va.
// Used to create a guard page under the user stack.
void uvmclear(pagetable_t pagetable, uint64 va) {
    pte_t *pte = walk(pagetable, va, 0);
    if (pte == 0) {
        panic("uvmclear");
    }
    *pte &= ~PTE_U;
}

#if COW_ALLOC   //处理COW page fault，usertrap和copyout都需要
// TODO: [COW] Resolve a write fault on a copy-on-write page.
    //
    // Requirements:
    // - reject faults that are not real COW faults
    // - preserve the old page contents
    // - give the faulting process a writable private mapping when needed
    // - avoid unnecessary copying when the page is no longer shared
    // - update physical-page ownership metadata correctly
int cow_handle_fault(pagetable_t pagetable, uint64 va) {
    uint64 a = PGROUNDDOWN(va);

    pte_t *pte = walk(pagetable, a, 0);

    if (pte == 0) return -1;    //存在PTE
    if ((*pte & PTE_V) == 0) return -1; //有效映射
    if ((*pte & PTE_U) == 0) return -1; //用户空间
    if ((*pte & PTE_COW) == 0) return -1; //有COW标志位

    uint64 oldpa = PTE2PA(*pte);    //物理地址
    uint flags = PTE_FLAGS(*pte);
    int ref = kgetref((void *)oldpa);

    if (ref < 1) {
        return -1; 
    }
    if (ref == 1) { //当前进程已经是唯一引用者
        flags = (flags & ~PTE_COW) | PTE_W;
        *pte = PA2PTE(oldpa) | flags;   //更新PTE，物理地址不变
    } 
    else {  //有程序共享旧物理页
        void *newpa = kalloc();
        if (newpa == 0) {
            return -1; 
        }
        memmove(newpa, (void *)oldpa, PGSIZE);
        flags = (flags & ~PTE_COW) | PTE_W;
        *pte = PA2PTE(newpa) | flags;   //让PTE指向newpa,把页表特定位置的物理地址改了

        kfree((void *)oldpa);
    }
    return 0;
}
#endif

// TODO: [COW] Kernel writes to user memory must also respect COW.
    // If the destination page is a COW mapping, resolve it before writing
    // through pa0. The physical page used for the final memmove() must be
    // the current private writable page.
int copyout(    //kernel to user
    pagetable_t pagetable, uint64 dstva, char *src, uint64 len) {
    while (len > 0) {
        uint64 va0 = PGROUNDDOWN(dstva);
        if (va0 >= MAXVA) {
            return -1;
        }
        uint64 pa0 = lazy_alloc_walkaddr(pagetable, va0, 1);
        if (pa0 == 0) {
            return -1;
        }
        pte_t *pte = walk(pagetable, va0, 0);
        if (pte == 0) {
            return -1;
        }
#if COW_ALLOC
        if (*pte & PTE_COW) {
            if (cow_handle_fault(pagetable, va0) != 0) {
                return -1;
            }
            pa0 = lazy_alloc_walkaddr(pagetable, va0, 1);
            if (pa0 == 0) return -1;

            pte = walk(pagetable, va0, 0);
            if (pte == 0) return -1;
        }
#endif
        if ((*pte & PTE_W) == 0) {
            return -1;
        }

        uint64 n = PGSIZE - (dstva - va0);
        if (n > len) {
            n = len;
        }
        memmove((void *)(pa0 + (dstva - va0)), src, (uint)n);

        len -= n;
        src += n;
        dstva = va0 + PGSIZE;
    }
    return 0;
}

//数据user→kernel,指定页表中的虚拟地址srcva开始，拷贝len个字节的数据到目的地址dst
int copyin(pagetable_t pagetable, char *dst, uint64 srcva, uint64 len) {
    while (len > 0) {
        uint64 va0 = PGROUNDDOWN(srcva);
        uint64 pa0 = lazy_alloc_walkaddr(pagetable, va0, 0);    //如果没有物理映射，会搬运初始化产生的数据
        if (pa0 == 0) {
            return -1;
        }

        uint64 n = PGSIZE - (srcva - va0);  //本页可拷贝字节数
        if (n > len) {
            n = len;
        }
        memmove(dst, (void *)(pa0 + (srcva - va0)), (uint)n);

        len -= n;
        dst += n;
        srcva = va0 + PGSIZE;
    }
    return 0;
}

// Copy a null-terminated string from user to kernel.
// Copy bytes to dst from virtual address srcva in a given page table,
// until a '\0', or max.
// Return 0 on success, -1 on error.
int copyinstr(pagetable_t pagetable, char *dst, uint64 srcva, uint64 max) {
    int got_null = 0;

    while (got_null == 0 && max > 0) {
        uint64 va0 = PGROUNDDOWN(srcva);
        uint64 pa0 = lazy_alloc_walkaddr(pagetable, va0, 0);
        if (pa0 == 0) {
            return -1;
        }

        uint64 n = PGSIZE - (srcva - va0);
        if (n > max) {
            n = max;
        }

        char *p = (char *)(pa0 + (srcva - va0));
        while (n > 0) {
            if (*p == '\0') {
                *dst = '\0';
                got_null = 1;
                break;
            }
            *dst = *p;
            dst++;
            p++;
            n--;
            max--;
        }

        srcva = va0 + PGSIZE;
    }

    return got_null ? 0 : -1;
}
