# NexOS 已保存的课程实验分支

本目录保存本机 `/home/wendy/nexos` 中 lab1～lab4 四个本地分支的源码、说明和现有报告。当前工作区另在 AI 分支，其归档见 [NexOS-AI](../NexOS-AI/ARCHIVE.md)。

| 本地分支 | 完整提交号 | 当时提交说明 | 文件数 |
|---|---|---|---:|
| lab1 | `7d54fb7cece536e25cf213ec98936cee95304be8` | 下载AI前保存修改 | 98 |
| lab2 | `d9e939e4b5b83a04b495688847c0f29d09c3dee5` | 保存我在lab2或当前分支的进度 | 98 |
| lab3 | `5f47580211aadf79021f865629e5dfbae2c23128` | lab3评测通过后的更改 | 106 |
| lab4 | `2cd132b8ab9d704ffbefe6f1751ed6caa3a83314` | hw555 | 109 |

## 查阅入口

- [lab1/README.md](lab1/README.md)：基础实验的源码与说明；`TEST.TXT` 和原 `AGENTS.md` 一并保留。
- [lab2/README.md](lab2/README.md)：AI service 相关版本，保留 `kernel/core/ai_service.c`、`user/ai_daemon.c` 等现有源码。
- [lab3/README.md](lab3/README.md)：包含 lazy allocation、COW 等内存管理实验的源码与测试。
- [lab4/README.md](lab4/README.md)：FAT16/文件系统实验、现有自测工具。
- [hw5 分析报告](lab4/hw5_basic_report.md) 与 [架构图](lab4/hw5_aios_arch.svg)：保留原文和原图，没有由本次归档代写或修改。分支名 lab4 不等同于报告的作业编号。

## 保存边界

四份目录都是对应提交的完整源码快照，排除了编辑器配置、编译数据库和临时 HTML 渲染文件。模型权重、模型 ZIP、运行环境和 Git 数据库没有上传。lab2 原先跟踪的两份分词器也保留；它们与 NexOS-AI 的相同文件具有相同 Git blob，Git 存储会复用这些内容。

提交说明里的“评测通过”等文字只代表当时的提交记录。本次没有编译、运行 QEMU、执行评分测试，也没有修改或补写课程核心代码、实验报告或测试结果。不能凭文件存在推断所有作业均已完成。

当前 AI 分支、索引、所有本地分支和模型文件均保持不变；这些目录直接从 Git 对象读取，不曾切换原工作区。`main` 的初始模板提交号记录在 SOURCE.json，未再复制一套基本重复的模板。

`MANIFEST.json` / `MANIFEST.tsv` 记录每个文件所属分支、完整提交、原相对路径、大小与 SHA-256；`EXCLUDED.json` 解释省略内容。`SHA256SUMS` 校验本目录除自身外的全部文件，可在此目录运行 `sha256sum -c SHA256SUMS`。
