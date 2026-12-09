#include "types.h"
#include "riscv.h"
#include "proc.h"
#include "defs.h"
#include "memlayout.h"
#include "cpu.h"
#include "param.h"
#include "log.h"

extern void kernelvec(void);
extern void virtio_disk_isr(void);
extern char trampoline[];
extern char uservec[];
extern char userret[];

static struct spinlock tickslock;
static uint ticks;

static void clearsip_ssip(void) {
    // Clear SSIP (bit 1). Other bits may be read-only.
    w_sip(r_sip() & ~2L);
}

static void on_timer_tick(void) {
    // Keep a single global tick source on hart 0.
    if (cpuid() != 0) {
        return;
    }
    acquire(&tickslock);
    ticks++;
    wakeup(&ticks);
    release(&tickslock);
}

uint ticks_get(void) {
    acquire(&tickslock);
    uint t = ticks;
    release(&tickslock);
    return t;
}

int ticks_sleep(uint n) {
    acquire(&tickslock);
    uint start = ticks;
    while ((uint)(ticks - start) < n) {
        struct proc *p = myproc();
        if (p && p->killed) {
            release(&tickslock);
            return -1;
        }
        sleep(&ticks, &tickslock);
    }
    release(&tickslock);
    return 0;
}

void trap_init(void) {
    if (cpuid() == 0) {
        static int once = 0;
        if (!once) {
            initlock(&tickslock, "ticks");
            ticks = 0;
            once = 1;
        }
    }
    w_stvec((uint64)kernelvec);
    clearsip_ssip();
    LOG_INFO("trap_init done on hart %d", cpuid());
    // Don't enable interrupts here; let the scheduler do it.
}

//TODO[COW][Lazy-allocation]
    // TODO: [Lazy-allocation]Dispatch remaining valid lazy/mmap faults to proc.c.
    // Invalid addresses and protection faults should kill only the faulting process, not panic the kernel.
    // TODO: [COW]Detect and resolve writes to COW pages.
    // Only a real COW store fault should be handled here. Other page faults must fall through to the lazy/mmap handler below.
void usertrap(void) {   //内核处理所有用户态异常的总入口
    struct proc *p = myproc();
    if (p == 0 || p->trapframe == 0) {
        panic("usertrap: no proc");
    }

    if (r_sstatus() & SSTATUS_SPP) {    //Supervisor Previous Privilege由内核态触发
        panic("usertrap: not from user");
    }

    w_stvec((uint64)kernelvec); //将汇编函数kernelvec起始物理地址，写入stvec控制寄存器 Supervisor Trap Vector Entry

    uint64 scause = r_scause(); //异常原因 读取Supervisor Cause Register
    p->trapframe->epc = r_sepc();   //触发异常指令在用户态的虚拟地址

    if (scause == SCAUSE_ECALL_U) { //系统调用
        if (p->killed) {
            proc_exit(-1);
        }
        p->trapframe->epc += 4; //处理完系统调用后从ecall的下一条指令继续执行
        intr_on();  //开启内核态中断响应
        syscall();
    } 
    else if (scause >> 63) {    // Interrupt异步中断，scause最高位为1
        uint64 code = scause & 0xfff;
        if (code == SCAUSE_SSI) {   //Supervisor Software Interrupt
            clearsip_ssip();
            on_timer_tick();
            if (p->state == RUNNING) {
                yield();
            }
        } 
        else if (code == SCAUSE_SEI) {  //Supervisor External Interrupt
            int irq = plic_claim();
            if (irq == UART0_IRQ) {
                uart_isr();
            } 
            else if (irq == VIRTIO0_IRQ) {
                virtio_disk_isr();
            }
            if (irq) {
                plic_complete(irq);
            }
        } 
        else {
            printf("[usertrap] unknown interrupt scause=%p\n", scause);
        }
    } 
    else {  //  Lazy allocation / COW
        uint64 code = scause & 0xfff;
        uint64 fault_va = r_stval();    //触发缺页异常的具体虚拟地址
        if (code == LOAD_PAGE_FAULT || code == STORE_PAGE_FAULT) {   // Page Fault: code 13 = Load Page Fault, code 15 = Store/AMO Page Fault.

            int handled = 0;
#if COW_ALLOC
            if (code == STORE_PAGE_FAULT) { //正常情况下不会触发读异常，若触发也是lazy处理
                if (fault_va < p->sz) {
                    pte_t *pte = walk(p->pagetable, fault_va, 0); 
                    
                    if (pte != 0 && (*pte & PTE_V) && (*pte & PTE_COW)) {
                        if (cow_handle_fault(p->pagetable, fault_va) == 0) {
                            handled = 1; 
                        } else {    //COW 处理失败
                            printf("[usertrap] COW allocation failed: pid=%d, va=%p\n", p->pid, fault_va);
                            p->killed = 1;
                            handled = 1; // 同样需要标记为 handled，防止错误地进入lazy allocation
                        }
                    }
                }
            }
#endif
            if (!handled) {
                int is_store = (code == STORE_PAGE_FAULT);
                
                if (proc_handle_page_fault(fault_va, is_store) == -1) { // 如果返回 -1，说明无法修复
                    printf("[usertrap] unhandled page fault: pid=%d, va=%p, scause=%p, sepc=%p\n", 
                           p->pid, fault_va, scause, r_sepc());
                    
                    p->killed = 1;  //杀死当前进程
                }
            } 
        }
        else {  
            printf("[usertrap] unexpected exception: pid=%d, scause=%p, sepc=%p, stval=%p\n",
                    p->pid, scause, r_sepc(), fault_va);
            p->killed = 1;
        }

        if (p->killed) {
        proc_exit(-1);
        }
    }
    usertrapret();  //放在最外面！！！
}

//将执行权从内核空间返回到用户空间
void usertrapret(void) {
    struct proc *p = myproc();
    if (p == 0 || p->trapframe == 0 || p->pagetable == 0) {
        panic("usertrapret: no proc");
    }

    intr_off(); //关闭外部中断

    // Set up trap vector for user mode.
    uint64 vec = TRAMPOLINE + (uint64)(uservec - trampoline);
    w_stvec(vec);

    // Set up trampoline info to get back into the kernel on the next trap.
    p->trapframe->kernel_satp = r_satp();   // 内核页表
    p->trapframe->kernel_sp = p->kstack_top;    // 内核页表
    p->trapframe->kernel_trap = (uint64)usertrap;   // 内核处理函数入口
    p->trapframe->kernel_hartid = (uint64)cpuid();

    // Set up sstatus for sret to user mode.
    uint64 x = r_sstatus();
    x &= ~SSTATUS_SPP;   // 清除 SPP 位：确保 sret 后进入用户态
    x |= SSTATUS_SPIE;   // 设置 SPIE 位：确保返回用户态后开启中断 Supervisor Previous Interrupt Enable
    x &= ~SSTATUS_FS_MASK;
    x |= SSTATUS_FS_DIRTY;
    w_sstatus(x);

    w_sepc(p->trapframe->epc);  //设置程序计数器

    // Jump into the trampoline's userret.
    uint64 fn = TRAMPOLINE + (uint64)(userret - trampoline);
    uint64 user_satp = MAKE_SATP(p->pagetable);
    ((void (*)(uint64, uint64))fn)(TRAPFRAME, user_satp);

    panic("usertrapret");
}

void kerneltrap(struct trapframe_s *tf) {
    (void)tf;
    uint64 scause = r_scause();
    uint64 sepc = r_sepc();
    uint64 sstatus = r_sstatus();

    // 判断是否为中断 (最高位为1)
    if (scause >> 63) {
        // ... (原有的中断处理逻辑保持不变)
        uint64 code = scause & 0xfff;
        if (code == SCAUSE_SSI) {
            clearsip_ssip();
            on_timer_tick();
            struct proc *p = myproc();
            if (p && p->state == RUNNING) {
                yield(); 
            }
            w_sepc(sepc);
            w_sstatus(sstatus);
            return;
        } else if (code == SCAUSE_SEI) {
            int irq = plic_claim();
            if (irq == UART0_IRQ) {
                uart_isr();
            } else if (irq == VIRTIO0_IRQ) {
                virtio_disk_isr();
            } else if (irq) {
                printf("[kerneltrap] unexpected irq=%d\n", irq);
            }
            if (irq) {
                plic_complete(irq);
            }
            w_sepc(sepc);
            w_sstatus(sstatus);
            return;
        }
    } else {
        // 处理异常 (Exception)
        uint64 code = scause & 0xfff;
        
        // Kernel should never execute ECALL for syscalls.
        if (code == SCAUSE_ECALL_S) {
            panic("kerneltrap: ecall");
        }
    }

    printf("[trap] scause=%p sepc=%p stval=%p sip=%p\n", scause, r_sepc(), r_stval(), r_sip());
    panic("kerneltrap");
}
