# VisPruner

先按视觉编码器的 [CLS] 注意力保留重要 Token，再从其余候选中迭代删除余弦相似度高的冗余项。按图像块的原位置合并两部分，进入 LLM 前完成筛选，生成时开启 KV cache。

[论文](https://arxiv.org/abs/2412.01818v2) · [上游 Theia-4869/VisPruner @ aefa01adc7](https://github.com/Theia-4869/VisPruner/tree/aefa01adc7c7ce6334e880c88225e90cede760d1) · [版本与文件校验值](src/upstream.json)

## 代码与修改

[源码差异](src/changes.patch) 包含视觉编码器 FP16 加载和 576 Token 未裁剪分支。[基线入口](experiments/run_unpruned_baseline.py) 启用该分支。各任务分别保留 [7B 选择题](experiments/m1_vispruner_aokvqa.py)、[13B 选择题](experiments/m2_vispruner_aokvqa.py)、[图像描述](experiments/m3_vispruner_nocaps.py) 和 [物体判断](experiments/pope_vispruner.py) 代码。

A3 固定 288 个 Token，改变 `important_ratio`。默认值 0.50 复用 M1。A4 在 POPE 上比较全随机、全高注意力、重要项加随机补齐、重要项加去重补齐。指定 `--keep 58` 可以列出这四组实验。

该版本上游采用 [Apache-2.0](src/LICENSE)。

## 运行

PyTorch 2.1.2、Transformers 4.37.2、bitsandbytes 0.45.5。NoCaps 评分需要 FastV 的 Python 环境和 Java。 具体依赖见 [requirements.txt](requirements.txt)。从 `URP/` 执行 `bash VisPruner/scripts/prepare.sh` 获取固定版本并应用补丁，按[总说明](../README.md#复现指南)准备环境、模型和数据。已完成准备的目录可直接使用下面的命令。

```bash
bash VisPruner/scripts/run.sh M1 --dataset pope --keep 58
bash VisPruner/scripts/run.sh A3 --case A3-VisPruner-r0.25-288-aokvqa
bash VisPruner/scripts/run.sh A4 --keep 58
```

默认预览命令。加 `--execute` 才启动推理，写入 `runs/VisPruner/`。原实验脚本保留部分早期编号，各轮以清单中的 `case`、`run` 为准。

## 归档

| 实验 | 运行参数 | 逐轮结果 |
| --- | --- | --- |
| M1 7B 主实验 | [配置与轮次](experiments/M1/runs.json) | [指标](results/M1) |
| M2 13B 主实验 | [配置与轮次](experiments/M2/runs.json) | [指标](results/M2) |
| A1 随机选择 | [配置与轮次](experiments/A1/runs.json) | [指标](results/A1) |
| A3 重要比例 | [配置与轮次](experiments/A3/runs.json) | [指标](results/A3) |
| A4 多样性对照 | [配置与轮次](experiments/A4/runs.json) | [指标](results/A4) |

另见[历史批次](results/history)和[跨方法结果](../results.md)。
