#include "user.h"
#include "fcntl.h"

#define MAXLINE 256
#define MAXARGS 16  //命令行参数最大数量
#define READCHUNK 256   //单次读取数据块大小

/* 判断是否为空白字符（空格、制表符、回车），用于行内裁剪与参数切分。 */
static int isspace1(char c) {
    return c == ' ' || c == '\t' || c == '\r';
}

/* 从字符串开头跳过连续空白，返回第一个非空白字符的指针。 */
static char *skipspace(char *s) {
    while (*s && isspace1(*s)) {
        s++;
    }
    return s;
}

/* 去掉字符串尾部空白（原地修改）。 */
static void rstrip(char *s) {
    int n = (int)strlen(s);
    while (n > 0 && isspace1(s[n - 1])) {
        s[n - 1] = '\0';
        n--;
    }
}

/* 按块 read 脚本文件，并在内部缓冲中解析出“逻辑行”（以 \\n 分隔）。 */
struct line_reader {
    int fd; //文件描述符
    char buf[READCHUNK];
    int nbuf;   //缓冲区当前有效数据的字节数
    int off;    //下次从缓冲区读取的起始位置
    int eof;    //是否已达文件末尾
};

/* 初始化行读取器：绑定已打开的脚本 fd，清空缓冲区与 EOF 标记。 */
static void lr_init(struct line_reader *lr, int fd) {
    lr->fd = fd;
    lr->nbuf = 0;
    lr->off = 0;
    lr->eof = 0;
}

/*
 * 从脚本中读取一行（不含换行符），写入 out 并以 '\\0' 结尾。
 * 返回值：1=读到一行；0=EOF 且无未结束的半行；-1=read 失败；-2=超过 cap-1 字节。
 */
static int lr_readline(struct line_reader *lr, char *out, int cap) {
    int pos = 0;
    if (cap <= 0) {
        return -2;
    }

    for (;;) {
        if (lr->off >= lr->nbuf) {  //当前缓冲区已经读完
            if (lr->eof) {
                if (pos == 0) {
                    return 0;   //到达EOF且正常结束
                }
                out[pos] = '\0';
                return 1;   //读到一行
            }
            int n = read(lr->fd, lr->buf, sizeof(lr->buf)); //填充缓冲区
            if (n < 0) {
                return -1;
            }
            if (n == 0) {
                lr->eof = 1;
                continue;
            }
            lr->nbuf = n;
            lr->off = 0;
        }

        char c = lr->buf[lr->off++];
        if (c == '\r') {
            c = '\n';
        }
        if (c == '\n') {
            out[pos] = '\0';
            return 1;
        }
        if (pos + 1 >= cap) {
            return -2;
        }
        out[pos++] = c;
    }
}

/*
 * 将命令名转为可 exec 的路径：无前导 '/' 时补成 "/cmd"（与 sh 一致）。
 * 成功返回 0，缓冲区不足返回 -1。
 */
static int makepath(const char *cmd, char *path, int cap) {
    int i = 0;
    if (cmd[0] != '/') {
        if (cap < 2) {
            return -1;
        }
        path[i++] = '/';    //path[0]='/'
    }
    for (int j = 0; cmd[j] != '\0'; j++) {
        if (i + 1 >= cap) {
            return -1;
        }
        path[i++] = cmd[j];
    }
    path[i] = '\0';
    return 0;
}

/*
 * 按空白切分一行得到 argv[]，在 line 上原地写 '\\0' 截断各参数。
 * 与 sh.c 的 parseargs 行为一致；参数过多返回 -1。
 */
static int parseargs(char *line, char *argv[], int maxargs) {
    int argc = 0;   //argument count
    char *s = skipspace(line);  //跳过行首空格
    rstrip(s);

    while (*s) {
        if (argc + 1 >= maxargs) {
            return -1;
        }
        argv[argc++] = s;
        while (*s && !isspace1(*s)) {
            s++;
        }
        if (*s == '\0') {
            break;
        }
        *s = '\0';
        s = skipspace(s + 1);   //跨过刚才填入的 \0，寻找下一个非空格字符，继续循环
    }
    argv[argc] = 0;
    return argc;
}

 
/*
 * 预处理脚本中的一行：去掉首尾空白，跳过空行与以 '#' 开头的注释行，
 * 再调用 parseargs 得到 argc/argv。
 * 返回值：>0 为参数个数；0 表示本行无需执行；<0 表示参数过多等错误。
 */
static int prepare_argv(char *line, char *argv[], int maxargs) {
    char *work = line;

    rstrip(work);
    work = skipspace(work);
    if (work[0] == '\0') {
        return 0;
    }
    if (work[0] == '#') {
        return 0;
    }

    int argc = parseargs(work, argv, maxargs);
    if (argc < 0) {
        return -1;
    }
    return argc;
}

/*
 * 脚本解释器入口：打开脚本、逐行读取，对每行解析出命令后通过 fork/exec/wait 执行。
 * 用法：runscript <脚本路径>
 */
int main(int argc, char *argv[]) {
    if (argc < 2) {
        fprintf(2, "usage: runscript <script>\n");
        exit(1);
    }
 
    const char *script = argv[1];
    int fd;
    struct line_reader lr;
    char line[MAXLINE];
    char path[MAXLINE];
    char *cmd_argv[MAXARGS];

    if ((fd = open(script, O_RDONLY)) < 0) {    //打开脚本文件
        fprintf(2, "runscript: cannot open %s\n", script);
        exit(1);
    }

    lr_init(&lr, fd);   //初始化行读取器

    int status; //循环读取并处理每一行
    while ((status = lr_readline(&lr, line, sizeof(line))) > 0) {
        int cmd_argc = prepare_argv(line, cmd_argv, MAXARGS);
        
        if (cmd_argc == 0) {
            continue;
        }

        if (cmd_argc < 0) {
            fprintf(2, "runscript: too many arguments in line\n");
            close(fd);
            exit(1);
        }

        int pid = fork();
        if (pid < 0) {
            fprintf(2, "runscript: fork failed\n");
            close(fd);
            exit(1);
        }

        if (pid == 0) {
            if (makepath(cmd_argv[0], path, sizeof(path)) < 0) {
                fprintf(2, "runscript: command path too long\n");
                exit(1);
            }
            
            exec(path, cmd_argv);
            
            // 如果 exec 返回，说明执行失败（如找不到命令）
            fprintf(2, "runscript: exec %s failed\n", path);
            exit(1); 
        }

        // 父进程
        int child_status = 0;
        wait(&child_status); 

        if (child_status != 0) {    //exit(1)
            close(fd);
            exit(1);
        }
    }

    if (status < 0) {
        if (status == -2) {
            fprintf(2, "runscript: line too long\n");
        } else {
            fprintf(2, "runscript: error reading script\n");
        }
        close(fd);
        exit(1);
    }

    close(fd);
    exit(0);
}