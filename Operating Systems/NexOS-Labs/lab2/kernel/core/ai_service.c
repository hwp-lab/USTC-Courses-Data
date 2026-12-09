#include "types.h"
#include "defs.h"
#include "proc.h"
#include "spinlock.h"

#define AI_NREQ 8
#define AI_MAX_TOKENS 255
#define AI_MAX_PREDICT 32
#define AI_MAX_RESULT 255

enum ai_req_state {
    AIREQ_UNUSED = 0, // 空闲
    AIREQ_NEW,        // 已创建
    AIREQ_READY,      // 准备就绪
    AIREQ_RUNNING,    // 正在执行
    AIREQ_DONE,       // 执行完成
    AIREQ_FAILED,     // 执行失败
};

struct ai_request {
    int id;                         // 请求编号
    int owner_pid;                  // 提交者 pid
    int state;                      // 请求状态
    int err;                        // 错误码
    int token_count;                // 输入 token 数量
    int predict_count;              // 生成 token 数量
    int result_len;                 // 结果长度
    uint32 tokens[AI_MAX_TOKENS];   // 输入 token 缓冲
    char result[AI_MAX_RESULT + 1]; // 输出结果缓冲
};

struct ai_service {
    struct spinlock lock;           // 服务锁
    int next_id;                    // 下一个请求编号
    int worker_pid;                 // worker pid
    int worker_online;              // worker 在线标记
    int q[AI_NREQ];                 // 请求队列，保存槽位下标
    int qhead;                      // 队头
    int qtail;                      // 队尾
    int qcount;                     // 队列长度
    struct ai_request reqs[AI_NREQ]; // 请求表
} aisvc;

/*
 * Student starter guide:
 *
 * This branch keeps the current AIOS architecture:
 *
 *   user -> ai_call/ai_submit/ai_wait/ai_query
 *        -> kernel ai_service
 *        -> ai_daemon via ai_worker_* syscalls
 *        -> llm runtime
 *
 * You do not need to change user/ai_daemon.c or the llm runtime for the lab.
 * Your main job is to complete the kernel control plane in this file.
 *
 * Suggested staging:
 *
 * - Starter sync smoke path:
 *   ai_service_call() is already provided so students can quickly check
 *   the environment and syscall path before touching the real service.
 *
 * - Part 1:
 *   Build the real producer/consumer service path:
 *     ai_service_enqueue_tokens()  请求入队
 *     ai_service_worker_register() worker注册
 *     ai_service_worker_get()  worker获取任务
 *     ai_service_worker_complete() worker完成任务并回写
 *
 * - Part 2:
 *   Implement isolation and result semantics:
 *     ai_find_req_locked()
 *     ai_service_query()
 *     ai_service_wait()
 *   After those semantics are stable, do a final ai_call() cleanup:
 *     ai_service_call()
 *
 * The rest of the system is intentionally kept complete so you can focus on
 * OS concerns: request objects, sleep/wakeup, ownership, and one-shot result
 * consumption.
 */

static void ai_req_reset(struct ai_request *req) {
    memset(req, 0, sizeof(*req));
    req->state = AIREQ_UNUSED;
}

static __attribute__((unused)) int ai_req_busy(const struct ai_request *req) {
    return req->state == AIREQ_NEW || req->state == AIREQ_READY || req->state == AIREQ_RUNNING;
}

static __attribute__((unused)) struct ai_request *ai_find_slot_locked(void) {   //static表示只在该文件内部可见
    for (int i = 0; i < AI_NREQ; i++) {
        if (aisvc.reqs[i].state == AIREQ_UNUSED) {
            return &aisvc.reqs[i];
        }
    }
    return 0;
}

static __attribute__((unused)) struct ai_request *ai_find_req_locked(int reqid, int owner_pid) {
    for (int i = 0; i < AI_NREQ; i++) {
        struct ai_request *req = &aisvc.reqs[i];
        if (req->state == AIREQ_UNUSED || req->id != reqid) {
            continue;
        }
        if (req->owner_pid == owner_pid) {
            return req;
        }
        break;
    }
    return 0;
}

static __attribute__((unused)) struct ai_request *ai_find_req_by_id_locked(int reqid) {
    for (int i = 0; i < AI_NREQ; i++) {
        struct ai_request *req = &aisvc.reqs[i];
        if (req->state != AIREQ_UNUSED && req->id == reqid) {
            return req;
        }
    }
    return 0;
}

static int ai_append_text(char *out, int out_cap, int *pos, const char *text) {
    while (*text != '\0') {
        if (*pos >= out_cap - 1) {
            return -1;
        }
        out[*pos] = *text;
        (*pos)++;
        text++;
    }
    out[*pos] = '\0';
    return 0;
}

static int ai_append_u32(char *out, int out_cap, int *pos, uint32 value) {
    char digits[16];
    int nd = 0;

    do {
        digits[nd++] = (char)('0' + (value % 10));
        value /= 10;
    } while (value != 0 && nd < (int)sizeof(digits));

    if (*pos + nd >= out_cap) {
        return -1;
    }
    for (int i = nd - 1; i >= 0; i--) {
        out[*pos] = digits[i];
        (*pos)++;
    }
    out[*pos] = '\0';
    return 0;
}

/*
 * Course-provided helper for the starter sync smoke path.
 *
 * This is intentionally not the real ai_daemon path. Students do not need to
 * discover or call it themselves: ai_service_call() uses it until the final
 * Part 2 cleanup turns ai_call() into a real submit + wait wrapper.
 */
static __attribute__((unused)) int ai_sync_smoke_placeholder(
    const uint32 *tokens,
    int token_count,
    int predict_count,
    char *out,
    int out_cap
) {
    int pos = 0;

    if (out_cap <= 0) {
        return -1;
    }
    out[0] = '\0';

    if (ai_append_text(out, out_cap, &pos, "sync-smoke ") < 0) {
        return -1;
    }
    if (ai_append_text(out, out_cap, &pos, "predict=") < 0) {
        return -1;
    }
    if (ai_append_u32(out, out_cap, &pos, (uint32)predict_count) < 0) {
        return -1;
    }
    if (ai_append_text(out, out_cap, &pos, " prompt=") < 0) {
        return -1;
    }

    for (int i = 0; i < token_count && i < 4; i++) {
        if (i > 0 && ai_append_text(out, out_cap, &pos, "-") < 0) {
            return -1;
        }
        if (ai_append_u32(out, out_cap, &pos, tokens[i]) < 0) {
            return -1;
        }
    }

    if (token_count > 4 && ai_append_text(out, out_cap, &pos, "-more") < 0) {
        return -1;
    }
    return pos;
}

void ai_service_init(void) {
    initlock(&aisvc.lock, "ai_service");
    aisvc.next_id = 1;
    aisvc.worker_pid = 0;
    aisvc.worker_online = 0;
    aisvc.qhead = 0;
    aisvc.qtail = 0;
    aisvc.qcount = 0;
    for (int i = 0; i < AI_NREQ; i++) {
        ai_req_reset(&aisvc.reqs[i]);
        aisvc.q[i] = -1;
    }
}

static int ai_service_enqueue_tokens(   //ai_submit
                uint64 token_uva, //User Virtual Address
                int token_count, 
                int predict_count, 
                int *reqid_out) {
    struct proc *p = myproc();
    if (p == 0 || p->pagetable == 0) {
        return -1;
    }
    if (token_count <= 0 || token_count > AI_MAX_TOKENS || predict_count <= 0 || predict_count > AI_MAX_PREDICT) {
        return -1;
    }

    uint32 tokens[AI_MAX_TOKENS];
    memset(tokens, 0, sizeof(tokens));  //tokens全部填充0，创造内核空间缓冲区
    if (copyin(p->pagetable, (char *)tokens, token_uva, (uint64)token_count * sizeof(uint32)) < 0) {
        return -1;  //用户态数组到内核数据缓冲态拷贝失败
    }

    acquire(&aisvc.lock);   //防止请求写了一半被读走

    if (!aisvc.worker_online) { //没有worker注册当前
        release(&aisvc.lock);
        return -1;
    }

    int slot;
    struct ai_request *req_ptr;
    while ((req_ptr = ai_find_slot_locked()) == 0) { // 如果没找到，返回的是空指针 0
        sleep(&aisvc.reqs, &aisvc.lock);
    }
    slot = req_ptr - aisvc.reqs;    //两指针相减得到的就是相隔元素个数

    struct ai_request *req = &aisvc.reqs[slot];
    req->id = aisvc.next_id++;       // 分配唯一 ID 并递增
    req->owner_pid = p->pid;         // 记录是谁发起的请求，用于后期隔离
    req->token_count = token_count;
    req->predict_count = predict_count;
    req->err = 0;
    req->result_len = 0;
    req->state = AIREQ_NEW;
    
    memmove(req->tokens, tokens, (uint64)token_count * sizeof(uint32)); //把Token数据搬到req->tokens
    
    req->state = AIREQ_READY;

    // 4. 将该请求的下标 push 进环形队列
    aisvc.q[aisvc.qtail] = slot;
    aisvc.qtail = (aisvc.qtail + 1) % AI_NREQ;
    aisvc.qcount++;

    wakeup(&aisvc.qcount);  //唤醒worker

    *reqid_out = req->id;   //分配好的ID

    release(&aisvc.lock);
    return 0;
}

int ai_service_worker_register(void) {  //请求注册
    struct proc *p = myproc();  //当前正在执行这段代码的进程
    if (p == 0 || p->pagetable == 0) {
        return -1;
    }

    acquire(&aisvc.lock);   //防止两个进程同时尝试注册

    if (aisvc.worker_online) {
        if (aisvc.worker_pid == p->pid) {   //重复注册
            release(&aisvc.lock);
            return 0;
        }
        release(&aisvc.lock);   //另一个worker在线
        return -1;
    }

    aisvc.worker_pid = p->pid;
    aisvc.worker_online = 1;

    // printf("[kernel] ai_service: worker registered, pid=%d\n", p->pid);

    release(&aisvc.lock);
    return 0; // 注册成功
}

int ai_service_worker_get(  //worker获取任务
                uint64 token_uva, 
                int token_cap, 
                uint64 reqid_uva, 
                uint64 predict_uva) {
    struct proc *p = myproc();
    if (p == 0 || p->pagetable == 0 || token_cap <= 0 || token_cap > AI_MAX_TOKENS ||
        reqid_uva == 0 || predict_uva == 0) {
        return -1;
    }

    acquire(&aisvc.lock);

    if (!aisvc.worker_online || p->pid != aisvc.worker_pid) {   //未注册
        release(&aisvc.lock);
        return -1;
    }

    while (aisvc.qcount == 0) { //队空
        if (!aisvc.worker_online) { //等待期间被杀死
            release(&aisvc.lock);
            return -1;
        }
        sleep(&aisvc.qcount, &aisvc.lock);  //在qcount等待
    }

    int slot = aisvc.q[aisvc.qhead];    //出队
    aisvc.qhead = (aisvc.qhead + 1) % AI_NREQ;
    aisvc.qcount--;

    struct ai_request *req = &aisvc.reqs[slot];
    if (req->state != AIREQ_READY) {
        panic("worker_get: request not ready");
    }
    req->state = AIREQ_RUNNING;

    int req_id = req->id;   //提取关键信息，防止copyout导致睡眠
    int t_count = req->token_count;
    int p_count = req->predict_count;

    if (token_cap < t_count) {  //缓冲区容量不足
        req->state = AIREQ_FAILED;
        req->err = -1; // 容量不足错误码
        wakeup(req);   // 唤醒在前台等结果的进程
        release(&aisvc.lock);
        return -1;
    }

    release(&aisvc.lock);   //copyout执行要释放2锁

    if (copyout(p->pagetable, token_uva, (char *)req->tokens, t_count * sizeof(uint32)) < 0)
        goto copy_failed;
    if (copyout(p->pagetable, reqid_uva, (char *)&req_id, sizeof(int)) < 0)
        goto copy_failed;
    if (copyout(p->pagetable, predict_uva, (char *)&p_count, sizeof(int)) < 0)
        goto copy_failed;

    return t_count;

copy_failed:    //写回失败
    acquire(&aisvc.lock);
    req->state = AIREQ_FAILED;
    req->err = -2; // 拷贝失败错误码
    wakeup(req);   //叫醒req
    release(&aisvc.lock);
    return -1;
}

int ai_service_worker_complete( //worker完成任务并回写
                int reqid, 
                uint64 out_uva, 
                int out_len, 
                int status) {
    struct proc *p = myproc();
    if (p == 0 || p->pagetable == 0 || reqid <= 0) {
        return -1;
    }

    char result[AI_MAX_RESULT + 1];
    memset(result, 0, sizeof(result));

    acquire(&aisvc.lock);

    if (!aisvc.worker_online || p->pid != aisvc.worker_pid) {   //检查是否是注册的合法worker
        release(&aisvc.lock);
        return -1;
    }

    struct ai_request *req = 0;
    for (int i = 0; i < AI_NREQ; i++) { //根据 reqid 找到请求
        if (aisvc.reqs[i].id == reqid) {
            req = &aisvc.reqs[i];
            break;
        }
    }
    if (req == 0 || req->state != AIREQ_RUNNING) {  //未找到或不在运行
        release(&aisvc.lock);
        return -1;
    }

    release(&aisvc.lock);

    int copy_success = 1; // 标记本次用户态数据复制是否成功

    if (status == 0) {  // worker 报告推理成功
        if (out_len < 0 || out_len > AI_MAX_RESULT) {
            copy_success = 0; // 长度非法
        } 
        else if (out_len > 0) {
            if (copyin(p->pagetable, result, out_uva, out_len) < 0) {   //用户态结果拉进内核results
                copy_success = 0; // 发生缺页错误或地址非法
            }
        }
    } 
    else {
        copy_success = 0;
    }

    acquire(&aisvc.lock);

    req = 0;    //二次查找，防止打开锁时req被异常清理
    for (int i = 0; i < AI_NREQ; i++) {
        if (aisvc.reqs[i].id == reqid) {
            req = &aisvc.reqs[i];
            break;
        }
    }
    if (req == 0 || req->state != AIREQ_RUNNING) {
        release(&aisvc.lock);
        return -1;
    }

    if (status == 0 && copy_success) {
        req->err = 0;
        req->result_len = out_len;
        memmove(req->result, result, out_len); // 安全地搬运到全局结构中
        req->state = AIREQ_DONE;
    } 
    else {
        req->err = -1;       // 设为负值表示错误
        req->result_len = 0; // 清空长度
        req->state = AIREQ_FAILED;
    }

    wakeup(req);

    release(&aisvc.lock);
    return 0;
}

void ai_service_proc_exit(int pid) {
    if (pid <= 0) {
        return;
    }

    acquire(&aisvc.lock);
    if (!aisvc.worker_online || aisvc.worker_pid != pid) {
        release(&aisvc.lock);
        return;
    }

    aisvc.worker_online = 0;
    aisvc.worker_pid = 0;
    for (int i = 0; i < AI_NREQ; i++) {
        struct ai_request *req = &aisvc.reqs[i];
        if (ai_req_busy(req)) {
            req->err = -1;
            req->result_len = 0;
            req->state = AIREQ_FAILED;
            wakeup(req);
        }
        aisvc.q[i] = -1;
    }
    aisvc.qhead = 0;
    aisvc.qtail = 0;
    aisvc.qcount = 0;
    wakeup(&aisvc);
    wakeup(&aisvc.qcount);
    release(&aisvc.lock);
}

int ai_service_submit(uint64 token_uva, int token_count, int predict_count) {
    int reqid = -1;
    if (ai_service_enqueue_tokens(token_uva, token_count, predict_count, &reqid) < 0) {
        return -1;
    }
    return reqid;
}

int ai_service_query(int reqid, uint64 st_uva) {    //
    struct proc *p = myproc();
    if (p == 0 || p->pagetable == 0 || reqid <= 0) {
        return -1;
    }

    struct ai_status st;
    memset(&st, 0, sizeof(st));

    acquire(&aisvc.lock);

    struct ai_request *req = ai_find_req_locked(reqid, p->pid); //查找请求，已经满足所有权

    if (req == 0) { //查找失败
        release(&aisvc.lock);
        return -1;
    }

    st.reqid = req->id;
    st.state = req->state;
    st.err = req->err;
    st.result_len = req->result_len;

    release(&aisvc.lock);

    if (copyout(p->pagetable, st_uva, (char *)&st, sizeof(st)) < 0) {
        return -1;
    }

    return 0; // 查询成功
}

int ai_service_wait(int reqid, uint64 out_uva, int out_cap) {   //
    struct proc *p = myproc();
    if (p == 0 || p->pagetable == 0 || reqid <= 0 || out_cap <= 0 || out_cap > AI_MAX_RESULT + 1) {
        return -1;
    }

    char temp_result[AI_MAX_RESULT + 1];    //函数内部定义的局部变量，不会被别的进程改写；aisvc全局定义的，会被改写
    int res_len = 0;
    int err = 0;

    acquire(&aisvc.lock);

    struct ai_request *req = ai_find_req_locked(reqid, p->pid);
    if (req == 0) { //未找到
        release(&aisvc.lock);
        return -1; 
    }

    while (req->state == AIREQ_NEW ||   //请求处理结束前睡眠等待
           req->state == AIREQ_READY || 
           req->state == AIREQ_RUNNING) {
        sleep(req, &aisvc.lock);
    }

    if (req->state == AIREQ_FAILED) {
        err = req->err ? req->err : -1;
        req->state = AIREQ_UNUSED;
        wakeup(&aisvc.reqs); 
        release(&aisvc.lock);
        return err;
    }

    res_len = req->result_len;
    if (res_len > out_cap) {
        res_len = out_cap; 
    }
    
    memmove(temp_result, req->result, res_len); //内核的全局数据区->临时缓冲区

    req->state = AIREQ_UNUSED;
    
    wakeup(&aisvc.reqs); 

    release(&aisvc.lock);

    if (copyout(p->pagetable, out_uva, temp_result, res_len) < 0) {
        return -1; // 用户的指针可能越界或者非法了
    }

    return res_len;
}

int ai_service_call(uint64 token_uva, int token_count, int predict_count, uint64 out_uva, int out_cap) {
    int reqid = 0;

    if (ai_service_enqueue_tokens(token_uva, token_count, predict_count, &reqid) < 0) {
        return -1;
    }   //同步调用不是不排队，而是调用者会一直等

    return ai_service_wait(reqid, out_uva, out_cap);
}
/*
int ai_service_call(uint64 token_uva, int token_count, int predict_count, uint64 out_uva, int out_cap) {
    
     * Starter sync smoke path:
     * - This path is provided by the course.
     * - It gives you a quick synchronous sanity check before they start
     *   the real async service work.
     *
     * Part 2 final check:
     * - After query/wait semantics are stable, remove this smoke path.
     * - Re-implement ai_service_call() as:
     *     reqid = ai_service_submit(...)
     *     if (reqid < 0) return -1;
     *     return ai_service_wait(reqid, out_uva, out_cap);
     
    struct proc *p = myproc();
    if (p == 0 || p->pagetable == 0 || out_uva == 0) {
        return -1;
    }
    if (token_count <= 0 || token_count > AI_MAX_TOKENS || predict_count <= 0 || predict_count > AI_MAX_PREDICT ||
        out_cap <= 0 || out_cap > AI_MAX_RESULT + 1) {
        return -1;
    }

    uint32 tokens[AI_MAX_TOKENS];
    char result[AI_MAX_RESULT + 1];
    memset(tokens, 0, sizeof(tokens));
    memset(result, 0, sizeof(result));

    if (copyin(p->pagetable, (char *)tokens, token_uva, (uint64)token_count * sizeof(uint32)) < 0) {
        return -1;
    }

    acquire(&aisvc.lock);
    struct ai_request *req = ai_find_slot_locked();
    if (req == 0) {
        release(&aisvc.lock);
        return -1;
    }

    req->id = aisvc.next_id++;
    req->owner_pid = p->pid;
    req->state = AIREQ_NEW;
    req->err = 0;
    req->token_count = token_count;
    req->predict_count = predict_count;
    req->result_len = 0;
    memmove(req->tokens, tokens, (uint64)token_count * sizeof(uint32));
    req->state = AIREQ_READY;
    req->state = AIREQ_RUNNING;
    release(&aisvc.lock);

    int n = ai_sync_smoke_placeholder(req->tokens, req->token_count, req->predict_count, result, out_cap);

    acquire(&aisvc.lock);
    if (n < 0 || n > AI_MAX_RESULT) {
        req->err = -1;
        req->result_len = 0;
        req->state = AIREQ_FAILED;
        ai_req_reset(req);
        release(&aisvc.lock);
        return -1;
    }

    req->err = 0;
    req->result_len = n;
    memmove(req->result, result, (uint64)n + 1);
    req->state = AIREQ_DONE;
    release(&aisvc.lock);

    if (copyout(p->pagetable, out_uva, result, (uint64)n + 1) < 0) {
        acquire(&aisvc.lock);
        ai_req_reset(req);
        release(&aisvc.lock);
        return -1;
    }

    acquire(&aisvc.lock);
    ai_req_reset(req);
    release(&aisvc.lock);
    return n;
}
*/