#ifndef __FILE_H__
#define __FILE_H__

#include "types.h"
#include "sleeplock.h"
#include "fs.h"

#define NOFILE 16   //单个进程打开文件的数量上限
#define NFILE 64    //系统总打开文件数上限
#define NINODE 64

enum filetype {
    FD_NONE = 0,
    FD_PIPE,    //缓冲区
    FD_CONSOLE, //终端or控制台设备
    FD_INODE,   //index node 普通文件or目录
    FD_GPU, //模拟的GPU设备
};

struct pipe;

struct inode {
    uint dev;   //设备号
    uint inum;  //i-node编号
    int ref;
    struct sleeplock lock;
    int valid;

    short type;
    short major;    //主设备号
    short minor;
    short nlink;
    uint size;
    uint addrs[NDIRECT + 1];    //文件数据在磁盘上的实际物理块地址
};

struct file {
    enum filetype type;
    int ref;
    char readable;
    char writable;
    struct pipe *pipe;
    struct inode *ip;
    uint off;
};

void fileinit(void);
struct file *filealloc(void);
struct file *filedup(struct file *f);
void fileclose(struct file *f);
int filestat(struct file *f, uint64 addr);
int fileread(struct file *f, uint64 addr, int n);
int filewrite(struct file *f, uint64 addr, int n);
int fileioctl(struct file *f, int cmd, uint64 arg);

#endif
