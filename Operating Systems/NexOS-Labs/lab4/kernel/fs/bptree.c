#include "types.h"
#include "defs.h"
#include "bptree.h"

struct bptree_node {
    int leaf;   //是否为叶子节点
    int nkey;   //前节点实际Key数量
    char *keys[BPTREE_MAX_KEYS + 1];    //内部结点存储索引键，叶子结点存储具体key
    struct bptree_node *child[BPTREE_MAX_KEYS + 2];
    struct bptree_values values[BPTREE_MAX_KEYS + 1];   //仅用于叶子结点，存储数据本身
    struct bptree_node *next;   //仅用于叶子结点，形成链表
};

void bptree_init(struct bptree *tree, bptree_alloc_fn alloc, void *arg) {
    if (tree == 0) {
        return;
    }
    tree->root = 0;
    tree->alloc = alloc;
    tree->alloc_arg = arg;
    tree->oom = 0;
}

void bptree_reset(struct bptree *tree) {
    if (tree == 0) {
        return;
    }
    tree->root = 0;
    tree->oom = 0;
}

static void *bptree_alloc(struct bptree *tree, uint n) {
    if (tree == 0 || tree->alloc == 0) {
        return 0;
    }
    void *p = tree->alloc(n, tree->alloc_arg);
    if (p == 0) {
        tree->oom = 1;
    }
    return p;
}
//比较B+树的key与Token是否相等
static int bptree_keycmp_token(const char *key, const char *token, int len) {
    int i = 0;
    while (key[i] != 0 && i < len) {
        uchar kc = (uchar)key[i];
        uchar tc = (uchar)token[i];
        if (kc != tc) {
            return (int)kc - (int)tc;
        }
        i++;
    }
    if (key[i] == 0 && i == len) {
        return 0;
    }
    return key[i] == 0 ? -1 : 1;    //key<token返回负数
}
//为要插入的key分配内存并创建副本
static char *bptree_strdup_key(struct bptree *tree, const char *key, int len) {
    char *s = (char *)bptree_alloc(tree, (uint)(len + 1));
    if (s == 0) {
        return 0;
    }
    memmove(s, key, (uint)len);
    s[len] = 0;
    return s;
}
//values中查找是否有value
int bptree_values_contains(struct bptree_values *values, void *value) { //void *通用指针
    if (values == 0 || value == 0) {
        return 0;
    }
    for (struct bptree_value_chunk *c = values->head; c; c = c->next) {
        for (int i = 0; i < c->n; i++) {
            if (c->values[i] == value) {    //比较内存地址
                return 1;
            }
        }
    }
    return 0;
}

static int bptree_values_add(struct bptree *tree, struct bptree_values *values, void *value) {
    if (values == 0 || value == 0) {
        return -1;
    }
    if (bptree_values_contains(values, value)) {    //已经存在
        return 0;
    }
    if (values->tail == 0 || values->tail->n >= BPTREE_VALUES_PER_CHUNK) {
        struct bptree_value_chunk *chunk =
            (struct bptree_value_chunk *)bptree_alloc(tree, sizeof(*chunk));
        if (chunk == 0) {
            return -1;
        }
        if (values->tail) {
            values->tail->next = chunk;
        } else {
            values->head = chunk;
        }
        values->tail = chunk;
    }
    values->tail->values[values->tail->n++] = value;
    values->count++;
    return 0;
}

void bptree_values_remove(struct bptree_values *values, void *value) {
    if (values == 0 || value == 0) {
        return;
    }
    for (struct bptree_value_chunk *c = values->head; c; c = c->next) {
        for (int i = 0; i < c->n; i++) {
            if (c->values[i] == value) {
                for (int j = i + 1; j < c->n; j++) {
                    c->values[j - 1] = c->values[j];
                }
                c->n--;
                values->count--;
                return;
            }
        }
    }
}
//节点构造
static struct bptree_node *bptree_new_node(struct bptree *tree, int leaf) {
    struct bptree_node *node = (struct bptree_node *)bptree_alloc(tree, sizeof(*node));
    if (node == 0) {
        return 0;
    }
    memset(node, 0, sizeof(*node)); //内存清零，防止有残留数据
    node->leaf = leaf;
    return node;
}
//[TODO B.1]     查找关键词key,找到返回对应链表，否则为0
struct bptree_values *bptree_lookup(struct bptree *tree, const char *key, int len) {
    if (tree == 0 || key == 0 || len <= 0) {
        return 0;
    }
    struct bptree_node *node = tree->root;
    while (node) {
        if (node->leaf) {
            for (int i = 0; i < node->nkey; i++) {
                int cmp = bptree_keycmp_token(node->keys[i], key, len);
                if (cmp == 0) {
                    return &node->values[i];
                }
                if (cmp > 0) {  //key>value了还没找到
                    break;
                }
            }
            return 0;
        }

        int i = 0;
        while (i < node->nkey && bptree_keycmp_token(node->keys[i], key, len) <= 0) {
            i++;
        }
        node = node->child[i];
    }
    return 0;
}
//[TODO B.2]    分裂叶子节点
static int bptree_split_leaf(struct bptree *tree, struct bptree_node *node,
                             char **promoted, //输出参数，写入复制到父节点的 key
                             struct bptree_node **right) {//新产生的右节点
    struct bptree_node *r = bptree_new_node(tree, 1);
    if (r == 0) {
        return -1;
    }

    int mid = node->nkey / 2;
    int rn = node->nkey - mid;
    for (int i = 0; i < rn; i++) {  //旧节点后半部分的keys和values复制到新节点中
        r->keys[i] = node->keys[mid + i];
        r->values[i] = node->values[mid + i];
        node->keys[mid + i] = 0;
        memset(&node->values[mid + i], 0, sizeof(node->values[mid + i]));
    }
    r->nkey = rn;
    node->nkey = mid;

    r->next = node->next;
    node->next = r;
    *promoted = r->keys[0]; //右侧节点第一个键向上提升为索引
    *right = r; //新产生的右节点
    return 0;
}
//[TODO B.3]    分裂内部结点
static int bptree_split_internal(struct bptree *tree, struct bptree_node *node,
                                 char **promoted, //向上提升的键,内部节点分裂时,中间键直接存入父节点作为索引
                                 struct bptree_node **right) {  //分裂后创建的新右节点
    struct bptree_node *r = bptree_new_node(tree, 0);
    if (r == 0) {
        return -1;
    }

    int mid = node->nkey / 2;
    int old_nkey = node->nkey;
    *promoted = node->keys[mid];    //父节点自己去挂孩子

    int rn = old_nkey - mid - 1;
    for (int i = 0; i < rn; i++) {  //mid之后的键全部转移到新节点r中
        r->keys[i] = node->keys[mid + 1 + i];
        node->keys[mid + 1 + i] = 0;    //清空原节点对应位置
    }
    for (int i = 0; i <= rn; i++) { //原mid之后的child移动到新节点r
        r->child[i] = node->child[mid + 1 + i];
        node->child[mid + 1 + i] = 0;
    }

    node->keys[mid] = 0;
    node->nkey = mid;
    r->nkey = rn;
    *right = r;
    return 0;
}
//[TODO B.4]   递归插入关键词 
static int bptree_insert_rec(struct bptree *tree, 
                             struct bptree_node *node,  //当前被处理的节点
                             const char *key, int len, void *value,
                             char **promoted, //如分裂要提升/复制的key
                             struct bptree_node **right) {
    *promoted = 0;  //若结束时仍0，说明不分裂
    *right = 0;

    if (node->leaf) {   //叶子节点
        int pos = 0;
        while (pos < node->nkey) {
            int cmp = bptree_keycmp_token(node->keys[pos], key, len);
            if (cmp == 0) { //key已经存在，直接添加value
                return bptree_values_add(tree, &node->values[pos], value);
            }
            if (cmp > 0) {  //找到插入位置
                break;
            }
            pos++;
        }

        char *dup = bptree_strdup_key(tree, key, len);  //为要插入的key分配内存并创建副本
        if (dup == 0) {
            return -1;
        }
        struct bptree_values vals;
        memset(&vals, 0, sizeof(vals));
        if (bptree_values_add(tree, &vals, value) < 0) {    //初始化新的值链表
            return -1;
        }

        for (int i = node->nkey; i > pos; i--) {    //pos后的数据右移
            node->keys[i] = node->keys[i - 1];
            node->values[i] = node->values[i - 1];
        }
        node->keys[pos] = dup;
        node->values[pos] = vals;
        node->nkey++;

        if (node->nkey <= BPTREE_MAX_KEYS) {
            return 0;
        }
        return bptree_split_leaf(tree, node, promoted, right);
    }

    int idx = 0;
    while (idx < node->nkey && bptree_keycmp_token(node->keys[idx], key, len) <= 0) {
        idx++;  //确定key应该进入的分支
    }

    char *child_promoted = 0;
    struct bptree_node *child_right = 0;
    if (bptree_insert_rec(tree, node->child[idx], key, len, value,
                          &child_promoted, &child_right) < 0) {
        return -1;
    }
    if (child_promoted == 0 || child_right == 0) {  //子节点没有分裂，插入结束
        return 0;
    }

    for (int i = node->nkey; i > idx; i--) {
        node->keys[i] = node->keys[i - 1];
    }
    for (int i = node->nkey + 1; i > idx + 1; i--) {
        node->child[i] = node->child[i - 1];
    }
    node->keys[idx] = child_promoted;   //接受子节点分裂的提升key
    node->child[idx + 1] = child_right; //child_right的key应该大于child_promoted
    node->nkey++;

    if (node->nkey <= BPTREE_MAX_KEYS) {
        return 0;
    }
    return bptree_split_internal(tree, node, promoted, right);
}
//[TODO B.5]    插入入口与根节点变化
int bptree_insert(struct bptree *tree, const char *key, int len, void *value) {
    if (tree == 0 || len <= 0 || value == 0) {
        return -1;
    }
    if (tree->root == 0) {
        tree->root = bptree_new_node(tree, 1);
        if (tree->root == 0) {
            return -1;
        }
    }

    char *promoted = 0;
    struct bptree_node *right = 0;
    if (bptree_insert_rec(tree, tree->root, key, len, value, &promoted, &right) < 0) {
        return -1;
    }
    if (promoted == 0 || right == 0) {  //没分裂，插入结束
        return 0;
    }

    struct bptree_node *new_root = bptree_new_node(tree, 0);    //根节点分裂
    if (new_root == 0) {
        return -1;
    }
    new_root->keys[0] = promoted;
    new_root->child[0] = tree->root;
    new_root->child[1] = right;
    new_root->nkey = 1;
    tree->root = new_root;
    return 0;
}
