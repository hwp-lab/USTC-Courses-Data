#ifndef __BUF_H__
#define __BUF_H__

#include "types.h"
#include "sleeplock.h"

#define BSIZE 512  // 块大小

struct buf {    //内存与磁盘之间的中转站
    int valid;    // 数据是否已从磁盘读入
    int disk;     // 是否已被驱动程序拥有
    uint dev;   
    uint blockno; // 扇区号
    struct sleeplock lock;
    uint refcnt;    //引用计数
    struct buf *prev;
    struct buf *next;
    uchar data[BSIZE];  //长度为BSIZE的块数据
};

void binit(void);
struct buf* bread(uint dev, uint blockno);  //返回已锁定的 struct buf *
void bwrite(struct buf* b);
void brelse(struct buf* b);

#endif
