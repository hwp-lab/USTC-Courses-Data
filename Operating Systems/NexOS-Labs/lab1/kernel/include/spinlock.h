#ifndef __SPINLOCK_H__
#define __SPINLOCK_H__

#include "types.h"

struct cpu;

// Simple spinlock.
struct spinlock {
    uint locked;          // 0空，1被锁定
    char name[16];        // Name (debugging)
    struct cpu *cpu;      // 防止同一个CPU连续两次上锁
};

void initlock(struct spinlock *lk, char *name);
void acquire(struct spinlock *lk);  //上锁
void release(struct spinlock *lk);
int holding(struct spinlock *lk);   //状态查询

#endif

