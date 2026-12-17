# 多模态大模型的高效推理与加速机制研究

本项目是中国科学技术大学本科生研究计划（URP）的实验记录。以 LLaVA-1.5 为基础，复现 FastV、FasterVLM 和 VisPruner，比较视觉 Token 的裁剪位置和选择规则对回答质量、推理耗时与峰值显存的影响。

实验对齐了模型权重、评测样本和保留数量。除了比较三种方法，还在各自的实现里用随机选择替换原策略，并单独检验 VisPruner 的相似度去重对物体判断的影响。

[完整结果与逐轮记录](results.md) · [论文阅读笔记](reading.md) · [复现指南](#复现指南)

## 三种视觉 Token 裁剪方法

| 方法与论文 | 裁剪位置 | 本实验的选择规则 |
| --- | --- | --- |
| [FastV](FastV/README.md) · [论文](https://arxiv.org/abs/2403.06764) | LLM 前 K 层之后 | 默认 K=2。对上一层最后一个查询位置的多头注意力取平均，保留视觉位置中得分最高的部分 |
| [FasterVLM](FasterVLM/README.md) · [论文](https://arxiv.org/abs/2412.01818v1) | 进入 LLM 前 | 按视觉编码器中 [CLS] 对图像块的注意力排序 |
| [VisPruner](VisPruner/README.md) · [论文](https://arxiv.org/abs/2412.01818v2) | 进入 LLM 前 | 先保留高注意力 Token，再从其余候选中按余弦相似度去重，按原位置合并 |

![FastV、FasterVLM 与 VisPruner 的裁剪流程](images/mechanisms.png)

图中数量只用于说明机制。后两种方法链接到同一 arXiv 条目的不同版本。示意图沿用论文的模块顺序，实际实现可以先得到选择掩码、投影完整特征后再筛选。因此本文只将进入 LLM 的序列缩短计入方法差异，不假定投影层也节省了计算。

## 实验设置

在 RTX 3090 上运行 LLaVA-1.5-7B 和 13B，语言模型采用 4-bit NF4 量化，视觉编码器使用 FP16，生成时采用贪心解码。原图对应 576 个视觉 Token，分别保留 576、288、144、58 和 29 个，约对应 0%、50%、75%、90% 和 95% 的裁剪率。

| 数据集 | 任务 | 评测规模 | 指标 | 生成上限 |
| --- | --- | ---: | --- | ---: |
| A-OKVQA | 图像选择题 | 验证集 1,145 题 | 准确率（%） | 1 Token |
| NoCaps | 图像描述 | 验证集固定抽取 1,000 张，种子 45 | CIDEr × 100 | 64 Token |
| COCO POPE | 判断指定物体是否存在 | 500 张图，8,910 题 | 三个负样本分组的正类 F1 等权平均 × 100 | 1 Token |

每轮预热 5 个样本，在 `model.generate()` 前后同步 CUDA，测量单样本墙钟耗时。计时包含视觉编码、裁剪与生成，排除加载、读图、预处理、分词、写盘和离线评分。显存记录 PyTorch 峰值已分配量。多轮配置先逐轮计算，再对同一指标取算术平均。

## 主实验

M1 对应 7B，M2 对应 13B。下表选取保留 58 个视觉 Token 的结果。加粗数字表示同一模型、同一任务下三种方法中的最高分。

| 模型 | 方法 | A-OKVQA | NoCaps | POPE |
| --- | --- | ---: | ---: | ---: |
| 7B | FastV | 70.83 | 76.07 | 57.88 |
| 7B | FasterVLM | **73.45** | 87.53 | 75.83 |
| 7B | VisPruner | 72.75 | **89.42** | **80.06** |
| 13B | FastV | 74.76 | **98.55** | 66.26 |
| 13B | FasterVLM | **77.73** | 96.67 | 74.06 |
| 13B | VisPruner | 77.12 | 95.65 | **77.64** |

![两种模型在三项任务上的得分随保留数量的变化](images/quality.png)

各图横轴按实验档位等距排列。保留 288 个 Token 时，7B 在 A-OKVQA 上的准确率为 76.33% 至 76.59%，未裁剪时为 75.55%。压缩到 58 个后，三种方法在 POPE 上的差距达到 22.18 分。此时两种模型在 A-OKVQA 上均以 FasterVLM 得分最高，在 POPE 上均以 VisPruner 得分最高，NoCaps 的排序则随模型规模变化。

### 耗时与显存

![相对同一方法未裁剪基线的单样本中位耗时](images/time.png)

每种实现以自身在相同模型、相同任务下的未裁剪中位耗时为 100%。7B 保留 288 个 Token 时，三种方法在 A-OKVQA 上的中位耗时均缩短约 23%。在 NoCaps 上，FastV 缩短约 24%，FasterVLM 增加约 11%，VisPruner 基本持平。另有一组 [NoCaps 补充测速](analysis/nocaps_latency/README.md) 分别测量自然结束与固定输出长度。

![峰值已分配显存占 24 GiB 的比例](images/memory.png)

按 24 GiB 折算，保留 58 个 Token 时，7B 的峰值显存占比约为 18.6% 至 19.4%，13B 约为 31.9% 至 32.9%。再降到 29 个，节省的显存有限。各配置的原始 MiB 数值见 [结果表 2、4](results.md)。

## 随机对照与消融

### A1 随机选择对照

固定模型、任务、裁剪位置和保留数量，在每种实现内改用随机选择。下图给出原策略得分减去种子 1、2、3 的随机得分均值，正值表示原策略得分较高。

![7B 原策略与随机选择均值的差异](images/random.png)

在 58 个 Token 下，FastV 的选择题准确率比随机选择高 4.13 个百分点，图像描述和物体判断得分分别低 9.28、12.67 分。同一档位下，VisPruner 在物体判断上比随机选择高 5.38 分。

### A2 裁剪层与 A3 重要 Token 比例

两项实验均在 7B 上保留 288 个 Token。FastV 将 K 从 1 调到 5 时，POPE 的平均 F1 × 100 从 80.66 升至 84.30，选择题准确率则在 K=2 时最高。VisPruner 分别将 25%、50%、75% 的保留预算分给高注意力 Token，三个任务在这一档的分数变化都较小。默认 K=2 和比例 0.50 直接复用 M1 对应结果。

### A4 多样性消融

在 7B 的 POPE 任务上固定总预算，比较四种选择方式。下表为 58 个 Token 的单轮实验，涉及随机选择的两行采用种子 1。

| 高注意力 Token | 剩余位置的选择方式 | 平均 F1 × 100 |
| ---: | --- | ---: |
| 0 | 随机选 58 个 | 74.62 |
| 58 | 无剩余位置 | 75.83 |
| 29 | 随机补齐 29 个 | 75.98 |
| 29 | 相似度去重后补齐 29 个 | **80.06** |

固定相同的 29 个高注意力 Token 后，去重补齐比随机补齐高 **4.08 分**。三个分组的漏报率下降 6.00 至 6.67 个百分点，误报率上升 0.43 至 1.93 个百分点。这里的单种子对照与 A1 的三种子均值分开统计。另一个 64 Token 预算的逐轮记录也保留在 [A4 结果](VisPruner/results/A4) 中。

## 结论与局限

中等裁剪比例在部分任务上能兼顾质量和速度。保留预算很小时，选择规则对物体判断的影响尤为明显。去重有助于减少漏报，同时可能带来更多误报。

相同保留量只对齐裁剪后的视觉序列长度。FastV 前 K 层仍处理全部视觉 Token，并关闭 KV cache，另外两种实现开启缓存。生成长度、注意力后端和软件版本都会影响耗时。13B 的 144、58 档补测允许共享 GPU，部分配置只有一轮，以上对比应限于本实验的模型、任务和运行条件。

## 复现指南

以下命令均从 `URP/` 运行。只复核数据和绘图时无需模型、数据集或 GPU。

```bash
python3 analysis/verify.py
python3 analysis/metrics.py
python3 -m pip install matplotlib
python3 analysis/plot.py
```

[核验脚本](analysis/verify.py) 检查各轮配置、命令参数、POPE 混淆矩阵、文档链接和汇总表数值。[统计脚本](analysis/metrics.py) 输出 CSV，[绘图脚本](analysis/plot.py) 读取相同的逐轮数据并更新四张结果图。机制示意图单独保存在 `images/`。

### 准备推理环境

使用 Linux、Bash、Git、Python 3.10 和支持对应 CUDA 版本的 NVIDIA 驱动。NoCaps 的 PTB 分词还需要 `java`。三套代码有不同的 Transformers 依赖，请分别建环境。`.conda` 为入口约定的解释器目录，也可使用同名的 venv。

```bash
for m in FastV FasterVLM VisPruner; do
    bash "$m/scripts/prepare.sh"
    python3.10 -m venv "$m/.conda"
    py="$m/.conda/bin/python"
    if [ "$m" = FastV ]; then
        "$py" -m pip install torch==2.0.1 torchvision==0.15.2 --index-url https://download.pytorch.org/whl/cu117
    else
        "$py" -m pip install torch==2.1.2 torchvision==0.16.2 --index-url https://download.pytorch.org/whl/cu121
    fi
    "$py" -m pip install -r "$m/requirements.txt"
done
```

`prepare.sh` 根据各自的 `src/upstream.json` 获取指定提交，校验补丁涉及的文件后应用 `src/changes.patch`。已存在的上游源码目录不会被覆盖。FastV 运行时优先加载上游自带的 LLaVA 与 Transformers。版本、许可证和修改范围见各方法的 README。

### 准备模型和数据

按各数据源的许可自行取得文件。可用软链接保持以下目录结构。推理脚本默认离线运行，需提前将模型配置指定的 CLIP 视觉编码器下载至 `HF_HOME="$PWD/hf_cache"` 对应的缓存。

| 相对路径 | 内容 |
| --- | --- |
| `models/llava-v1.5-7b/`、`models/llava-v1.5-13b/` | LLaVA-1.5 权重、分词器与配置 |
| `FastV/data/aokvqa/validation/` | 用 datasets 的 `save_to_disk` 保存的验证集，含 `image`、`question`、`choices`、`correct_choice_idx` |
| `datasets/nocaps/hf_mm_eval_c65247e/validation-*.parquet` | NoCaps 验证集，含 `id`、`media`、`image_open_images_id`、`answer` |
| `datasets/pope/llava_pope_test.jsonl` | LLaVA 的 POPE 问题清单 |
| `datasets/pope/coco/coco_pope_{random,popular,adversarial}.json` | 三组标签，每行一个 JSON 对象 |
| `datasets/pope/val2014/` | COCO 验证集图片 |

NoCaps 使用 [固定的样本 ID](analysis/nocaps_ids.json)。先用本地数据校验参考描述的摘要值并生成 `.runtime/nocaps_reference.json`。三种方法共用 FastV 环境中的 CIDEr 评分器。

```bash
FastV/.conda/bin/python analysis/prepare_nocaps.py
```

### 选择实验

各方法的 `experiments/<编号>/runs.json` 记录实际轮次、保留数量、随机种子和方法参数。以下命令默认只打印待执行的命令。确认环境与数据就绪后，在所选命令末尾添加 `--execute` 才会启动推理。可用 `CUDA_VISIBLE_DEVICES` 选择设备。

```bash
bash FastV/scripts/run.sh M1 --dataset aokvqa --keep 58
bash FasterVLM/scripts/run.sh M2 --dataset nocaps --keep 144
bash VisPruner/scripts/run.sh A1 --dataset pope --keep 58 --run seed1
bash FastV/scripts/run.sh A2 --case A2-FastV-K3-288-pope
bash VisPruner/scripts/run.sh A3 --case A3-VisPruner-r0.25-288-aokvqa
bash VisPruner/scripts/run.sh A4 --keep 58
```

新输出位于 `runs/<方法>/<编号>/<配置>/<轮次>/`，遇到同名目录会停止。归档结果在各方法的 `results/` 中，每轮 `metrics.json` 保留原始评分、计时和参数字段，POPE 还保留分组混淆矩阵。`results/history/` 用于历史对照。[跨方法汇总表](analysis/tables) 保留原批次的字段命名。

早期脚本、原始字段中出现的 M3、A3 等编号沿用当时的命名。检索时以目录和 `runs.json` 为准。仓库不含模型、数据集、逐样本预测或运行环境。
