# FasterVLM

从视觉编码器提取 [CLS] 对各图像块的注意力，按分数选出给定数量的视觉 Token。LLM 的所有层接收缩短后的序列，生成时开启 KV cache。

[论文](https://arxiv.org/abs/2412.01818v1) · [上游 Theia-4869/FasterVLM @ f5d5f12037](https://github.com/Theia-4869/FasterVLM/tree/f5d5f12037e105a51865ecb4b28a73cd86eb4921) · [版本与文件校验值](src/upstream.json)

## 代码与修改

[源码差异](src/changes.patch) 涉及 `clip_encoder.py` 和 `llava_arch.py`，将视觉编码器加载为 FP16，并增加真正绕过裁剪逻辑的 576 Token 基线。[基线入口](experiments/run_unpruned_baseline.py) 仅在对应评测进程中启用该分支。

[7B 选择题](experiments/m1_aokvqa.py)、[13B 选择题](experiments/m2_aokvqa.py)、[图像描述](experiments/m3_nocaps.py) 与 [物体判断](experiments/pope_fastervlm.py) 使用各自的评测入口。[随机对照](experiments/a1_random.py) 保持视觉预算相同。A4 归档包含提供给多样性实验的注意力与随机对照。

该版本上游采用 [Apache-2.0](src/LICENSE)。

## 运行

PyTorch 2.1.2、Transformers 4.37.2、bitsandbytes 0.45.5。NoCaps 复用 FastV 环境的分词与评分函数，需先准备两个环境和本地参考描述。 具体依赖见 [requirements.txt](requirements.txt)。从 `URP/` 执行 `bash FasterVLM/scripts/prepare.sh` 获取固定版本并应用补丁，按[总说明](../README.md#复现指南)准备环境、模型和数据。已完成准备的目录可直接使用下面的命令。

```bash
bash FasterVLM/scripts/run.sh M1 --dataset aokvqa --keep 576
bash FasterVLM/scripts/run.sh M2 --dataset nocaps --keep 144
bash FasterVLM/scripts/run.sh A1 --dataset pope --keep 58 --run seed1
```

默认预览命令。加 `--execute` 才启动推理，写入 `runs/FasterVLM/`。原实验脚本保留部分早期编号，各轮以清单中的 `case`、`run` 为准。

## 归档

| 实验 | 运行参数 | 逐轮结果 |
| --- | --- | --- |
| M1 7B 主实验 | [配置与轮次](experiments/M1/runs.json) | [指标](results/M1) |
| M2 13B 主实验 | [配置与轮次](experiments/M2/runs.json) | [指标](results/M2) |
| A1 随机选择 | [配置与轮次](experiments/A1/runs.json) | [指标](results/A1) |
| A4 多样性对照 | [配置与轮次](experiments/A4/runs.json) | [指标](results/A4) |

另见[历史批次](results/history)和[跨方法结果](../results.md)。
