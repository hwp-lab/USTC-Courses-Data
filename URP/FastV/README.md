# FastV

在 LLM 内按注意力裁剪视觉 Token。主实验前两层保留完整输入，然后按最后一个查询位置对各视觉位置的多头平均注意力取 Top-N。按原顺序收缩隐藏状态，保留所有文本 Token，关闭 KV cache。

[论文](https://arxiv.org/abs/2403.06764) · [上游 pkunlp-icler/FastV @ d1659729b5](https://github.com/pkunlp-icler/FastV/tree/d1659729b5bf1be225e99ee15783deeea80f63b1) · [版本与文件校验值](src/upstream.json)

## 代码与修改

[源码差异](src/changes.patch) 保留了 A-OKVQA 推理入口和 LLaMA 解码层的代码阅读注释及局部修改。in-place 裁剪来自上游。本项目的计时、随机选择、裁剪层对照与任务评测在 [实验代码](experiments) 中。上游示例的模型路径默认值在应用补丁前清空，实际运行通过 `--model-path` 传入。

[选择题计时](experiments/aokvqa_full_timing.py) 和 [NoCaps 计时](experiments/nocaps_a1_inplace_timing.py) 使用完整评测集或固定子集。[随机选择器](experiments/a3_random_selector.py) 只替换选择规则。[POPE 适配器](experiments/pope_fastv.py) 与 [评测逻辑](experiments/pope_eval.py) 分开保存。

该提交根目录未见统一许可证。随附的 [LLaVA 许可](src/LICENSE-LLaVA) 和 [Transformers 许可](src/LICENSE-transformers) 均为 Apache-2.0，各自适用于相应组件。

## 运行

PyTorch 2.0.1、bitsandbytes 0.41.0，加载上游 `src/transformers/src` 与 `src/LLaVA`。NoCaps 另需 Java 和 pycocoevalcap。 具体依赖见 [requirements.txt](requirements.txt)。从 `URP/` 执行 `bash FastV/scripts/prepare.sh` 获取固定版本并应用补丁，按[总说明](../README.md#复现指南)准备环境、模型和数据。已完成准备的目录可直接使用下面的命令。

```bash
bash FastV/scripts/run.sh M1 --dataset aokvqa --keep 58
bash FastV/scripts/run.sh A1 --dataset nocaps --keep 144 --run seed2
bash FastV/scripts/run.sh A2 --case A2-FastV-K3-288-pope
```

默认预览命令。加 `--execute` 才启动推理，写入 `runs/FastV/`。原实验脚本保留部分早期编号，各轮以清单中的 `case`、`run` 为准。

## 归档

| 实验 | 运行参数 | 逐轮结果 |
| --- | --- | --- |
| M1 7B 主实验 | [配置与轮次](experiments/M1/runs.json) | [指标](results/M1) |
| M2 13B 主实验 | [配置与轮次](experiments/M2/runs.json) | [指标](results/M2) |
| A1 随机选择 | [配置与轮次](experiments/A1/runs.json) | [指标](results/A1) |
| A2 裁剪层 | [配置与轮次](experiments/A2/runs.json) | [指标](results/A2) |
| A4 多样性对照 | [配置与轮次](experiments/A4/runs.json) | [指标](results/A4) |

另见[历史批次](results/history)和[跨方法结果](../results.md)。
