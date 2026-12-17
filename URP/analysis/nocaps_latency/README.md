# NoCaps 生成长度与推理耗时

这组实验单独考察开启 KV cache 后，生成长度对耗时比较的影响。只测试 7B 的 FasterVLM 和 VisPruner，保留 576、288、58 个视觉 Token。每个条件测三轮，共 36 轮，见 [逐轮记录](rounds.csv)。与主表的 1,000 图实验分开统计。

- 从主实验种子 45 对应的 1,000 张图片中，用种子 20261119 抽取 200 张，按固定次序评测。每轮先用前 5 张独立预热，再测全部 200 张。
- `natural` 沿用自然终止，最多生成 64 个 Token，记录 CIDEr × 100。`fixed32` 固定生成 32 个 Token，只用于计时，评分列留空。
- 表中保留单样本均值、中位数、P90 耗时（秒）、平均生成长度与峰值已分配显存（MiB）。每个配置和轮次只保留一条有效记录。

按[根目录说明](../../README.md#复现指南)准备三个环境、7B 权重和 NoCaps 数据。下列命令从 `URP/` 执行，第一条仅测试调度协议，第二条会启动 GPU 测速。可用 `--resume` 继续未完成的轮次。

```bash
python3 analysis/nocaps_latency/test_protocol.py
bash analysis/nocaps_latency/launch.sh --gpu 0 --output runs/nocaps_latency
```

[调度](run.py)负责生成任务、检查环境和汇总，[执行器](worker.py)负责固定样本、运行推理和计时，[公共模块](common.py)负责验证结果并计算指标。
