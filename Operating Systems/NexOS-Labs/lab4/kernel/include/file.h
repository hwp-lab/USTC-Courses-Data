#ifndef __FILE_H__
#define __FILE_H__

#include "types.h"
#include "sleeplock.h"

#ifndef CONFIG_FS_FAT16 //如果还没定义这个宏，就给它设置一个默认值
#define CONFIG_FS_FAT16 0
#endif

#define NOFILE 16
#define NFILE 64
#define NINODE 64

#define ROOTINO 1
#define DIRSIZ 14
#define MAXPATH 128

#define T_DIR 1
#define T_FILE 2
#define T_DEVICE 3

#define INODE_NADDR 13

//dirent{Directory Entry}定义
#if CONFIG_FS_FAT16
#define DIRENT_FAT16_NAME_LEN 11
#define DIRENT_FAT16_ATTR_VOLUME 0x08
#define DIRENT_FAT16_ATTR_LONG_NAME 0x0f    //长文件名条目
#define DIRENT_FAT16_NAME_FREE 0x00
#define DIRENT_FAT16_NAME_DELETED 0xe5  //文件已经被删除

struct dirent { //目录项
    uchar name[11]; //8.3短文件名，前8字节为主文件名，后3字节为扩展名
    uchar attr; //属性位
    uchar ntres;
    uchar crt_time_tenth;
    ushort crt_time;
    ushort crt_date;
    ushort last_acc_date;
    ushort first_cluster_hi;    //首簇号的高 16 位
    ushort wrt_time;
    ushort wrt_date;
    ushort first_cluster_lo;
    uint file_size; //普通文件的有效字节长度；目录固定为 0
} __attribute__((packed));  //不要为了内存对齐而在这个结构体里插入额外的填充字节
#else   //NexOS 在未开启FAT16时的原始状态
struct dirent {
    ushort inum;
    char name[DIRSIZ];
};
#endif

static inline uchar dirent_lower_char(uchar c) {
    if (c >= 'A' && c <= 'Z') {
        return (uchar)(c - 'A' + 'a');
    }
    return c;
}

static inline int dirent_is_visible(const struct dirent *entry) {
    if (entry == 0) {
        return 0;
    }
#if CONFIG_FS_FAT16
    if (entry->name[0] == DIRENT_FAT16_NAME_FREE || entry->name[0] == DIRENT_FAT16_NAME_DELETED) {
        return 0;
    }
    if ((entry->attr & DIRENT_FAT16_ATTR_LONG_NAME) == DIRENT_FAT16_ATTR_LONG_NAME) {
        return 0;
    }
    if (entry->attr & DIRENT_FAT16_ATTR_VOLUME) {
        return 0;
    }
    return 1;
#else
    return entry->inum != 0;
#endif
}

static inline void dirent_name_copy(const struct dirent *entry, char *out, int cap) {
    if (out == 0 || cap <= 0) {
        return;
    }
    out[0] = 0;
    if (!dirent_is_visible(entry)) {
        return;
    }
#if CONFIG_FS_FAT16
    int k = 0;
    if (entry->name[0] == '.') {
        while (k < cap - 1 && k < DIRENT_FAT16_NAME_LEN && entry->name[k] != ' ') {
            out[k] = (char)entry->name[k];
            k++;
        }
        out[k] = 0;
        return;
    }
    for (int i = 0; i < 8 && k < cap - 1; i++) {
        if (entry->name[i] == ' ') {
            break;
        }
        out[k++] = (char)dirent_lower_char(entry->name[i]);
    }
    if (entry->name[8] != ' ' && k < cap - 1) {
        out[k++] = '.';
        for (int i = 8; i < DIRENT_FAT16_NAME_LEN && k < cap - 1; i++) {
            if (entry->name[i] == ' ') {
                break;
            }
            out[k++] = (char)dirent_lower_char(entry->name[i]);
        }
    }
    out[k] = 0;
#else
    int i = 0;
    while (i < DIRSIZ && i < cap - 1 && entry->name[i] != 0) {
        out[i] = entry->name[i];
        i++;
    }
    out[i] = 0;
#endif
}

enum filetype {
    FD_NONE = 0,
    FD_PIPE,    //管道,用于进程间通信,它的读写逻辑是内存缓冲区
    FD_CONSOLE, //终端,指代键盘输入或屏幕输出
    FD_INODE,   //普通文件
    FD_GPU,
};

struct pipe;

struct inode {  //文件在内存中的索引结点
    uint dev;   //设备号
    uint inum;  //Inode编号
    int ref;    //引用计数
    struct sleeplock lock;
    int valid;

    short type; //上层inode类型，常见值为普通文件T_FILE和目录T_DIR
    short major;    //主设备号
    short minor;    //次设备号
    short nlink;    //记录有多少个目录项指向这个文件
    uint size;  //普通文件-有效字节数；目录-该目录可以使用的字节长度
    uint addrs[INODE_NADDR];    //0-FAT16 文件或子目录的首簇号 1-该inode对应标准目录项所在扇区号 2-该inode对应标准目录项在扇区内的字节偏移
};

struct file {   //内核中打开文件的实例
    enum filetype type;
    int ref;
    char readable;
    char writable;
    struct pipe *pipe;
    struct inode *ip;
    uint off;   //偏移量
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
