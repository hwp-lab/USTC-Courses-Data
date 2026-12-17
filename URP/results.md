# FastV、FasterVLM、VisPruner 实验结果

汇总更新日期为 2026-11-27；已补齐 A1 随机选择及 M2 13B 保留 144／58 token 的结果，历史实验结果保留。汇总覆盖 A-OKVQA、NoCaps 和 COCO POPE 的主实验、保留量消融、方法内部参数消融和随机对照，以及 POPE 的多样性消融。三个方法均使用 LLaVA-1.5。主表采用各方法的 FP16 视觉编码器结果，历史批次见附录。

| 数据集 | 评测样本 | 主要任务 | 质量指标 | 生成上限 |
| --- | --- | --- | --- | --- |
| V-AOKVQA | 验证集1,145题 | 图像多项选择问答 | 选项准确率 | 1 token |
| NoCaps | 验证集1,000图（seed 45） | 生成图像描述 | CIDEr × 100 | 64 token |
| COCO POPE | COCO val2014，500图、8,910题 | 判断图中是否存在指定物体 | 三组正类 F1 等权平均 × 100 | 1 token |

## 推理和计时口径

- 三套实现使用 RTX 3090、4-bit NF4 模型、FP16 视觉编码器和贪心解码。未裁剪基线保留 576 个视觉 token；7B 和 13B 均使用各实现的基线。
- FastV 执行 LLM 内的 in-place 裁剪，默认 K=2，并关闭 KV cache。
- FasterVLM 和 VisPruner 在进入 LLM 之前裁剪，VisPruner 默认重要比例为 0.50。在单 token 生成时，FasterVLM 和 VisPruner 的 `inputs_embeds` 入口会启用 KV cache。NoCaps 的这两种实现也开启 KV cache，FastV 仍关闭，因此 NoCaps 的耗时反映整套推理实现的差异。运行的注意力后端和软件版本也有差异。
- 正式对照每轮预热 5 个样本。耗时为 CUDA 同步的 `model.generate()` 墙钟时间，包含视觉编码、裁剪和生成。模型加载、数据读取、预处理、分词、写盘与离线评分在计时范围外。A-OKVQA 的历史入口还存在注意力输出设置差异，同一方法的不同批次也可能在不同设备上执行。
- 显存为 PyTorch 峰值已分配显存（MiB）。多轮配置的平均耗时、中位耗时和峰值显存是各轮指标的算术平均。A-OKVQA 以原实验的标准选项字母规则评分，跨数据集比较耗时应考虑各自的生成上限。

## 主实验与保留量对照

V-AOKVQA 指本报告的 A-OKVQA 验证集。表 1、3、5 每格为 **质量／中位耗时**，质量分别用准确率（%）、CIDEr × 100、平均 F1 × 100。表 2、4、6 每格为 **平均耗时／中位耗时／峰值显存**。耗时单位为秒/样本，显存单位为 MiB。

7B 和 13B 的 576 档使用各实现的未裁剪基线，其中 FasterVLM 和 VisPruner 为新增单轮结果，FastV 的 A-OKVQA 为三轮均值。288 档使用各方法的原策略。7B 的 144、58、29 档取历史保留量消融各一轮原策略结果，现归入 M1；新增 A1 随机组不替换主表。13B 的 29 档采用 2026-11-16 首次完整批次的单轮正式结果。13B 的 144 和 58 档采用 2026-11-26 至 2026-11-27 补充批次的单轮正式结果。288 档 A-OKVQA 每个配置跑三轮，NoCaps 和 POPE 对应档位每个配置取一轮。正式逐轮结果和来源见附录二、三。

‡ 新增 13B／144、58 token 的批次为 `20261126_154231`，3 种方法 × 2 个保留量 × 3 个数据集，共 18 组正式结果，于 2026-11-27 05:05:00 完成，退出码为 0。每组先验证前 5 条，正式运行另预热 5 条，再测量全部 1,145 题、1,000 张图或 8,910 题；FastV 使用 K=2，VisPruner 的 important_ratio=0.5，沿用各自 NF4／FP16、生成和缓存配置。正式结果通过加载前的 CUDA 数值健康检查。运行允许共享 GPU，表 3、4 中 ‡ 标记的耗时仅为本批次观测值。显存统计本进程的 PyTorch 峰值已分配显存。[18 组总汇总](analysis/tables/M2-all_methods_comparison.tsv)。首次失败的试跑未纳入统计。

### M1 · LLaVA-1.5-7B 质量与中位耗时（表1）

| 保留 token | 方法 | V-AOKVQA | NoCaps | POPE |
| ---: | --- | ---: | ---: | ---: |
| 576 | FastV（未裁剪） | [`75.55/0.2456`](FastV/results/M1/M1-Baseline-576-aokvqa) | [`99.68/3.9768`](FastV/results/M1/M1-Baseline-576-nocaps/round1/metrics.json) | [`85.74/0.2187`](FastV/results/M1/M1-Baseline-576-pope/round1/metrics.json) |
| 576 | FasterVLM（未裁剪） | [`75.55/0.2290`](FasterVLM/results/M1/M1-Baseline-576-aokvqa/round1/metrics.json) | [`99.62/0.7247`](FasterVLM/results/M1/M1-Baseline-576-nocaps/round1/metrics.json) | [`85.75/0.1967`](FasterVLM/results/M1/M1-Baseline-576-pope/round1/metrics.json) |
| 576 | VisPruner（未裁剪） | [`75.55/0.2456`](VisPruner/results/M1/M1-Baseline-576-aokvqa/round1/metrics.json) | [`99.62/0.7745`](VisPruner/results/M1/M1-Baseline-576-nocaps/round1/metrics.json) | [`85.75/0.1961`](VisPruner/results/M1/M1-Baseline-576-pope/round1/metrics.json) |
| 288 | FastV | [`76.51/0.1893`](FastV/results/M1/M1-FastV-288-aokvqa) | [`99.43/3.0303`](FastV/results/M1/M1-FastV-288-nocaps/round1/metrics.json) | [`82.64/0.1731`](FastV/results/M1/M1-FastV-288-pope/round1/metrics.json) |
| 288 | FasterVLM | [`76.59/0.1754`](FasterVLM/results/M1/M1-FasterVLM-288-aokvqa) | [`100.64/0.8075`](FasterVLM/results/M1/M1-FasterVLM-288-nocaps/round1/metrics.json) | [`86.03/0.1637`](FasterVLM/results/M1/M1-FasterVLM-288-pope/round1/metrics.json) |
| 288 | VisPruner | [`76.33/0.1899`](VisPruner/results/M1/M1-VisPruner-288-aokvqa) | [`100.22/0.7712`](VisPruner/results/M1/M1-VisPruner-288-nocaps/round1/metrics.json) | [`86.53/0.1640`](VisPruner/results/M1/M1-VisPruner-288-pope/round1/metrics.json) |
| 144 | FastV | [`76.24/0.1336`](FastV/results/M1/M1-FastV-144-aokvqa/round1/metrics.json) | [`94.55/2.4829`](FastV/results/M1/M1-FastV-144-nocaps/round1/metrics.json) | [`74.18/0.1247`](FastV/results/M1/M1-FastV-144-pope/round1/metrics.json) |
| 144 | FasterVLM | [`76.24/0.1180`](FasterVLM/results/M1/M1-FasterVLM-144-aokvqa/round1/metrics.json) | [`98.84/0.7370`](FasterVLM/results/M1/M1-FasterVLM-144-nocaps/round1/metrics.json) | [`83.55/0.1156`](FasterVLM/results/M1/M1-FasterVLM-144-pope/round1/metrics.json) |
| 144 | VisPruner | [`75.11/0.1300`](VisPruner/results/M1/M1-VisPruner-144-aokvqa/round1/metrics.json) | [`97.22/0.7070`](VisPruner/results/M1/M1-VisPruner-144-nocaps/round1/metrics.json) | [`84.76/0.1257`](VisPruner/results/M1/M1-VisPruner-144-pope/round1/metrics.json) |
| 58 | FastV | [`70.83/0.1153`](FastV/results/M1/M1-FastV-58-aokvqa/round1/metrics.json) | [`76.07/1.9213`](FastV/results/M1/M1-FastV-58-nocaps/round1/metrics.json) | [`57.88/0.0954`](FastV/results/M1/M1-FastV-58-pope/round1/metrics.json) |
| 58 | FasterVLM | [`73.45/0.0998`](FasterVLM/results/M1/M1-FasterVLM-58-aokvqa/round1/metrics.json) | [`87.53/0.7151`](FasterVLM/results/M1/M1-FasterVLM-58-nocaps/round1/metrics.json) | [`75.83/0.0853`](FasterVLM/results/M1/M1-FasterVLM-58-pope/round1/metrics.json) |
| 58 | VisPruner | [`72.75/0.1131`](VisPruner/results/M1/M1-VisPruner-58-aokvqa/round1/metrics.json) | [`89.42/0.7223`](VisPruner/results/M1/M1-VisPruner-58-nocaps/round1/metrics.json) | [`80.06/0.0962`](VisPruner/results/M1/M1-VisPruner-58-pope/round1/metrics.json) |
| 29 | FastV | [`64.19/0.1196`](FastV/results/M1/M1-FastV-29-aokvqa/round1/metrics.json) | [`53.03/1.7875`](FastV/results/M1/M1-FastV-29-nocaps/round1/metrics.json) | [`36.26/0.0938`](FastV/results/M1/M1-FastV-29-pope/round1/metrics.json) |
| 29 | FasterVLM | [`70.04/0.1050`](FasterVLM/results/M1/M1-FasterVLM-29-aokvqa/round1/metrics.json) | [`73.09/0.7386`](FasterVLM/results/M1/M1-FasterVLM-29-nocaps/round1/metrics.json) | [`67.29/0.0845`](FasterVLM/results/M1/M1-FasterVLM-29-pope/round1/metrics.json) |
| 29 | VisPruner | [`68.47/0.1182`](VisPruner/results/M1/M1-VisPruner-29-aokvqa/round1/metrics.json) | [`77.27/0.7463`](VisPruner/results/M1/M1-VisPruner-29-nocaps/round1/metrics.json) | [`71.34/0.0974`](VisPruner/results/M1/M1-VisPruner-29-pope/round1/metrics.json) |

### M1 · LLaVA-1.5-7B 耗时与显存（表2）

| 保留 token | 方法 | V-AOKVQA | NoCaps | POPE |
| ---: | --- | ---: | ---: | ---: |
| 576 | FastV（未裁剪） | [`0.2456/0.2456/6496.39`](FastV/results/M1/M1-Baseline-576-aokvqa) | [`4.1778/3.9768/4619.05`](FastV/results/M1/M1-Baseline-576-nocaps/round1/metrics.json) | [`0.2191/0.2187/4530.17`](FastV/results/M1/M1-Baseline-576-pope/round1/metrics.json) |
| 576 | FasterVLM（未裁剪） | [`0.2289/0.2290/4886.18`](FasterVLM/results/M1/M1-Baseline-576-aokvqa/round1/metrics.json) | [`0.7520/0.7247/5113.25`](FasterVLM/results/M1/M1-Baseline-576-nocaps/round1/metrics.json) | [`0.1970/0.1967/4851.39`](FasterVLM/results/M1/M1-Baseline-576-pope/round1/metrics.json) |
| 576 | VisPruner（未裁剪） | [`0.2455/0.2456/5843.96`](VisPruner/results/M1/M1-Baseline-576-aokvqa/round1/metrics.json) | [`0.8043/0.7745/5113.25`](VisPruner/results/M1/M1-Baseline-576-nocaps/round1/metrics.json) | [`0.1963/0.1961/4851.39`](VisPruner/results/M1/M1-Baseline-576-pope/round1/metrics.json) |
| 288 | FastV | [`0.1877/0.1893/5285.96`](FastV/results/M1/M1-FastV-288-aokvqa) | [`3.1977/3.0303/5198.28`](FastV/results/M1/M1-FastV-288-nocaps/round1/metrics.json) | [`0.1729/0.1731/4791.59`](FastV/results/M1/M1-FastV-288-pope/round1/metrics.json) |
| 288 | FasterVLM | [`0.1739/0.1754/4718.85`](FasterVLM/results/M1/M1-FasterVLM-288-aokvqa) | [`0.8320/0.8075/4784.66`](FasterVLM/results/M1/M1-FasterVLM-288-nocaps/round1/metrics.json) | [`0.1634/0.1637/4700.17`](FasterVLM/results/M1/M1-FasterVLM-288-pope/round1/metrics.json) |
| 288 | VisPruner | [`0.1885/0.1899/5057.06`](VisPruner/results/M1/M1-VisPruner-288-aokvqa) | [`0.8019/0.7712/4785.98`](VisPruner/results/M1/M1-VisPruner-288-nocaps/round1/metrics.json) | [`0.1641/0.1640/4700.17`](VisPruner/results/M1/M1-VisPruner-288-pope/round1/metrics.json) |
| 144 | FastV | [`0.1343/0.1336/4908.38`](FastV/results/M1/M1-FastV-144-aokvqa/round1/metrics.json) | [`2.5479/2.4829/4828.47`](FastV/results/M1/M1-FastV-144-nocaps/round1/metrics.json) | [`0.1247/0.1247/4634.37`](FastV/results/M1/M1-FastV-144-pope/round1/metrics.json) |
| 144 | FasterVLM | [`0.1192/0.1180/4699.57`](FasterVLM/results/M1/M1-FasterVLM-144-aokvqa/round1/metrics.json) | [`0.7662/0.7370/4699.57`](FasterVLM/results/M1/M1-FasterVLM-144-nocaps/round1/metrics.json) | [`0.1157/0.1156/4699.57`](FasterVLM/results/M1/M1-FasterVLM-144-pope/round1/metrics.json) |
| 144 | VisPruner | [`0.1311/0.1300/4778.44`](VisPruner/results/M1/M1-VisPruner-144-aokvqa/round1/metrics.json) | [`0.7328/0.7070/4699.57`](VisPruner/results/M1/M1-VisPruner-144-nocaps/round1/metrics.json) | [`0.1259/0.1257/4699.57`](VisPruner/results/M1/M1-VisPruner-144-pope/round1/metrics.json) |
| 58 | FastV | [`0.1159/0.1153/4757.64`](FastV/results/M1/M1-FastV-58-aokvqa/round1/metrics.json) | [`2.0366/1.9213/4706.56`](FastV/results/M1/M1-FastV-58-nocaps/round1/metrics.json) | [`0.0958/0.0954/4580.17`](FastV/results/M1/M1-FastV-58-pope/round1/metrics.json) |
| 58 | FasterVLM | [`0.1006/0.0998/4699.57`](FasterVLM/results/M1/M1-FasterVLM-58-aokvqa/round1/metrics.json) | [`0.7363/0.7151/4699.57`](FasterVLM/results/M1/M1-FasterVLM-58-nocaps/round1/metrics.json) | [`0.0855/0.0853/4699.57`](FasterVLM/results/M1/M1-FasterVLM-58-pope/round1/metrics.json) |
| 58 | VisPruner | [`0.1137/0.1131/4699.57`](VisPruner/results/M1/M1-VisPruner-58-aokvqa/round1/metrics.json) | [`0.7545/0.7223/4699.57`](VisPruner/results/M1/M1-VisPruner-58-nocaps/round1/metrics.json) | [`0.0963/0.0962/4699.57`](VisPruner/results/M1/M1-VisPruner-58-pope/round1/metrics.json) |
| 29 | FastV | [`0.1142/0.1196/4723.34`](FastV/results/M1/M1-FastV-29-aokvqa/round1/metrics.json) | [`1.8391/1.7875/4676.30`](FastV/results/M1/M1-FastV-29-nocaps/round1/metrics.json) | [`0.0939/0.0938/4580.17`](FastV/results/M1/M1-FastV-29-pope/round1/metrics.json) |
| 29 | FasterVLM | [`0.0998/0.1050/4699.57`](FasterVLM/results/M1/M1-FasterVLM-29-aokvqa/round1/metrics.json) | [`0.7647/0.7386/4699.57`](FasterVLM/results/M1/M1-FasterVLM-29-nocaps/round1/metrics.json) | [`0.0873/0.0845/4699.57`](FasterVLM/results/M1/M1-FasterVLM-29-pope/round1/metrics.json) |
| 29 | VisPruner | [`0.1129/0.1182/4699.57`](VisPruner/results/M1/M1-VisPruner-29-aokvqa/round1/metrics.json) | [`0.7701/0.7463/4699.57`](VisPruner/results/M1/M1-VisPruner-29-nocaps/round1/metrics.json) | [`0.1023/0.0974/4699.57`](VisPruner/results/M1/M1-VisPruner-29-pope/round1/metrics.json) |

7B 新增未裁剪基线结果分别来自 FasterVLM 的 [A-OKVQA](FasterVLM/results/M1/M1-Baseline-576-aokvqa/round1/metrics.json)、[NoCaps](FasterVLM/results/M1/M1-Baseline-576-nocaps/round1/metrics.json)、[POPE](FasterVLM/results/M1/M1-Baseline-576-pope/round1/metrics.json)，以及 VisPruner 的 [A-OKVQA](VisPruner/results/M1/M1-Baseline-576-aokvqa/round1/metrics.json)、[NoCaps](VisPruner/results/M1/M1-Baseline-576-nocaps/round1/metrics.json)、[POPE](VisPruner/results/M1/M1-Baseline-576-pope/round1/metrics.json)。

### M2 · LLaVA-1.5-13B 质量与中位耗时（表3）

| 保留 token | 方法 | V-AOKVQA | NoCaps | POPE |
| ---: | --- | ---: | ---: | ---: |
| 576 | FastV（未裁剪） | [`81.57/0.4187`](FastV/results/M2/M2-Baseline-576-aokvqa) | [`106.66/6.5983`](FastV/results/M2/M2-Baseline-576-nocaps/round1/metrics.json) | [`86.02/0.3775`](FastV/results/M2/M2-Baseline-576-pope/round1/metrics.json) |
| 576 | FasterVLM（未裁剪） | [`81.57/0.3924`](FasterVLM/results/M2/M2-FasterVLM-576-aokvqa/round1/metrics.json) | [`106.21/1.0314`](FasterVLM/results/M2/M2-FasterVLM-576-nocaps/round1/metrics.json) | [`86.03/0.3538`](FasterVLM/results/M2/M2-FasterVLM-576-pope/round1/metrics.json) |
| 576 | VisPruner（未裁剪） | [`81.48/0.4173`](VisPruner/results/M2/M2-VisPruner-576-aokvqa/round1/metrics.json) | [`106.21/1.0022`](VisPruner/results/M2/M2-VisPruner-576-nocaps/round1/metrics.json) | [`86.03/0.3557`](VisPruner/results/M2/M2-VisPruner-576-pope/round1/metrics.json) |
| 288 | FastV | [`81.05/0.3067`](FastV/results/M2/M2-FastV-288-aokvqa) | [`107.34/4.6553`](FastV/results/M2/M2-FastV-288-nocaps/round1/metrics.json) | [`84.75/0.2737`](FastV/results/M2/M2-FastV-288-pope/round1/metrics.json) |
| 288 | FasterVLM | [`80.79/0.2872`](FasterVLM/results/M2/M2-FasterVLM-288-aokvqa) | [`105.71/1.0422`](FasterVLM/results/M2/M2-FasterVLM-288-nocaps/round1/metrics.json) | [`85.81/0.2568`](FasterVLM/results/M2/M2-FasterVLM-288-pope/round1/metrics.json) |
| 288 | VisPruner | [`80.52/0.3062`](VisPruner/results/M2/M2-VisPruner-288-aokvqa) | [`106.21/1.0119`](VisPruner/results/M2/M2-VisPruner-288-nocaps/round1/metrics.json) | [`85.79/0.2648`](VisPruner/results/M2/M2-VisPruner-288-pope/round1/metrics.json) |
| 144 | FastV | [`80.61/0.2239`](FastV/results/M2/M2-FastV-144-aokvqa/round1/metrics.json)‡ | [`107.56/3.5953`](FastV/results/M2/M2-FastV-144-nocaps/round1/metrics.json)‡ | [`79.01/0.2205`](FastV/results/M2/M2-FastV-144-pope/round1/metrics.json)‡ |
| 144 | FasterVLM | [`80.00/0.2097`](FasterVLM/results/M2/M2-FasterVLM-144-aokvqa/round1/metrics.json)‡ | [`103.64/0.8340`](FasterVLM/results/M2/M2-FasterVLM-144-nocaps/round1/metrics.json)‡ | [`82.55/0.2047`](FasterVLM/results/M2/M2-FasterVLM-144-pope/round1/metrics.json)‡ |
| 144 | VisPruner | [`80.17/0.2258`](VisPruner/results/M2/M2-VisPruner-144-aokvqa/round1/metrics.json)‡ | [`102.78/0.8286`](VisPruner/results/M2/M2-VisPruner-144-nocaps/round1/metrics.json)‡ | [`83.36/0.2149`](VisPruner/results/M2/M2-VisPruner-144-pope/round1/metrics.json)‡ |
| 58 | FastV | [`74.76/0.1959`](FastV/results/M2/M2-FastV-58-aokvqa/round1/metrics.json)‡ | [`98.55/2.4899`](FastV/results/M2/M2-FastV-58-nocaps/round1/metrics.json)‡ | [`66.26/0.1597`](FastV/results/M2/M2-FastV-58-pope/round1/metrics.json)‡ |
| 58 | FasterVLM | [`77.73/0.1831`](FasterVLM/results/M2/M2-FasterVLM-58-aokvqa/round1/metrics.json)‡ | [`96.67/0.8526`](FasterVLM/results/M2/M2-FasterVLM-58-nocaps/round1/metrics.json)‡ | [`74.06/0.1464`](FasterVLM/results/M2/M2-FasterVLM-58-pope/round1/metrics.json)‡ |
| 58 | VisPruner | [`77.12/0.1955`](VisPruner/results/M2/M2-VisPruner-58-aokvqa/round1/metrics.json)‡ | [`95.65/0.8157`](VisPruner/results/M2/M2-VisPruner-58-nocaps/round1/metrics.json)‡ | [`77.64/0.1563`](VisPruner/results/M2/M2-VisPruner-58-pope/round1/metrics.json)‡ |
| 29 | FastV | [`70.48/0.1866`](FastV/results/M2/M2-FastV-29-aokvqa/round1/metrics.json) | [`78.61/2.2573`](FastV/results/M2/M2-FastV-29-nocaps/round1/metrics.json) | [`49.34/0.1493`](FastV/results/M2/M2-FastV-29-pope/round1/metrics.json) |
| 29 | FasterVLM | [`74.85/0.1778`](FasterVLM/results/M2/M2-FasterVLM-29-aokvqa/round1/metrics.json) | [`84.41/0.7377`](FasterVLM/results/M2/M2-FasterVLM-29-nocaps/round1/metrics.json) | [`64.82/0.1381`](FasterVLM/results/M2/M2-FasterVLM-29-pope/round1/metrics.json) |
| 29 | VisPruner | [`74.50/0.1879`](VisPruner/results/M2/M2-VisPruner-29-aokvqa/round1/metrics.json) | [`83.29/0.7255`](VisPruner/results/M2/M2-VisPruner-29-nocaps/round1/metrics.json) | [`69.58/0.1470`](VisPruner/results/M2/M2-VisPruner-29-pope/round1/metrics.json) |

### M2 · LLaVA-1.5-13B 耗时与显存（表4）

| 保留 token | 方法 | V-AOKVQA | NoCaps | POPE |
| ---: | --- | ---: | ---: | ---: |
| 576 | FastV（未裁剪） | [`0.4183/0.4187/10794.20`](FastV/results/M2/M2-Baseline-576-aokvqa) | [`6.8156/6.5983/7855.66`](FastV/results/M2/M2-Baseline-576-nocaps/round1/metrics.json) | [`0.3775/0.3775/7772.89`](FastV/results/M2/M2-Baseline-576-pope/round1/metrics.json) |
| 576 | FasterVLM（未裁剪） | [`0.3928/0.3924/8324.49`](FasterVLM/results/M2/M2-FasterVLM-576-aokvqa/round1/metrics.json) | [`1.0521/1.0314/8643.11`](FasterVLM/results/M2/M2-FasterVLM-576-nocaps/round1/metrics.json) | [`0.3542/0.3538/8272.11`](FasterVLM/results/M2/M2-FasterVLM-576-pope/round1/metrics.json) |
| 576 | VisPruner（未裁剪） | [`0.4171/0.4173/9821.23`](VisPruner/results/M2/M2-VisPruner-576-aokvqa/round1/metrics.json) | [`1.0201/1.0022/8643.11`](VisPruner/results/M2/M2-VisPruner-576-nocaps/round1/metrics.json) | [`0.3558/0.3557/8272.11`](VisPruner/results/M2/M2-VisPruner-576-pope/round1/metrics.json) |
| 288 | FastV | [`0.3037/0.3067/8905.11`](FastV/results/M2/M2-FastV-288-aokvqa) | [`4.8162/4.6553/8716.45`](FastV/results/M2/M2-FastV-288-nocaps/round1/metrics.json) | [`0.2729/0.2737/8172.80`](FastV/results/M2/M2-FastV-288-pope/round1/metrics.json) |
| 288 | FasterVLM | [`0.2845/0.2872/8073.05`](FasterVLM/results/M2/M2-FasterVLM-288-aokvqa) | [`1.0717/1.0422/8161.28`](FasterVLM/results/M2/M2-FasterVLM-288-nocaps/round1/metrics.json) | [`0.2574/0.2568/8021.23`](FasterVLM/results/M2/M2-FasterVLM-288-pope/round1/metrics.json) |
| 288 | VisPruner | [`0.3034/0.3062/8591.40`](VisPruner/results/M2/M2-VisPruner-288-aokvqa) | [`1.0356/1.0119/8166.90`](VisPruner/results/M2/M2-VisPruner-288-nocaps/round1/metrics.json) | [`0.2645/0.2648/8021.23`](VisPruner/results/M2/M2-VisPruner-288-pope/round1/metrics.json) |
| 144 | FastV | [`0.2248/0.2239/8320.75`](FastV/results/M2/M2-FastV-144-aokvqa/round1/metrics.json)‡ | [`3.6144/3.5953/8209.75`](FastV/results/M2/M2-FastV-144-nocaps/round1/metrics.json)‡ | [`0.2236/0.2205/7929.17`](FastV/results/M2/M2-FastV-144-pope/round1/metrics.json)‡ |
| 144 | FasterVLM | [`0.2107/0.2097/7949.63`](FasterVLM/results/M2/M2-FasterVLM-144-aokvqa/round1/metrics.json)‡ | [`0.8615/0.8340/7962.60`](FasterVLM/results/M2/M2-FasterVLM-144-nocaps/round1/metrics.json)‡ | [`0.2047/0.2047/7894.95`](FasterVLM/results/M2/M2-FasterVLM-144-pope/round1/metrics.json)‡ |
| 144 | VisPruner | [`0.2263/0.2258/8172.34`](VisPruner/results/M2/M2-VisPruner-144-aokvqa/round1/metrics.json)‡ | [`0.8423/0.8286/7962.60`](VisPruner/results/M2/M2-VisPruner-144-nocaps/round1/metrics.json)‡ | [`0.2148/0.2149/7894.95`](VisPruner/results/M2/M2-VisPruner-144-pope/round1/metrics.json)‡ |
| 58 | FastV | [`0.1959/0.1959/8087.32`](FastV/results/M2/M2-FastV-58-aokvqa/round1/metrics.json)‡ | [`2.5325/2.4899/7998.54`](FastV/results/M2/M2-FastV-58-nocaps/round1/metrics.json)‡ | [`0.1594/0.1597/7851.62`](FastV/results/M2/M2-FastV-58-pope/round1/metrics.json)‡ |
| 58 | FasterVLM | [`0.1838/0.1831/7881.06`](FasterVLM/results/M2/M2-FasterVLM-58-aokvqa/round1/metrics.json)‡ | [`0.8644/0.8526/7881.06`](FasterVLM/results/M2/M2-FasterVLM-58-nocaps/round1/metrics.json)‡ | [`0.1466/0.1464/7881.06`](FasterVLM/results/M2/M2-FasterVLM-58-pope/round1/metrics.json)‡ |
| 58 | VisPruner | [`0.1961/0.1955/8006.50`](VisPruner/results/M2/M2-VisPruner-58-aokvqa/round1/metrics.json)‡ | [`0.8511/0.8157/7881.06`](VisPruner/results/M2/M2-VisPruner-58-nocaps/round1/metrics.json)‡ | [`0.1561/0.1563/7881.06`](VisPruner/results/M2/M2-VisPruner-58-pope/round1/metrics.json)‡ |
| 29 | FastV | [`0.1773/0.1866/8035.60`](FastV/results/M2/M2-FastV-29-aokvqa/round1/metrics.json) | [`2.3144/2.2573/7950.19`](FastV/results/M2/M2-FastV-29-nocaps/round1/metrics.json) | [`0.1494/0.1493/7835.39`](FastV/results/M2/M2-FastV-29-pope/round1/metrics.json) |
| 29 | FasterVLM | [`0.1679/0.1778/7881.06`](FasterVLM/results/M2/M2-FasterVLM-29-aokvqa/round1/metrics.json) | [`0.7535/0.7377/7881.06`](FasterVLM/results/M2/M2-FasterVLM-29-nocaps/round1/metrics.json) | [`0.1381/0.1381/7881.06`](FasterVLM/results/M2/M2-FasterVLM-29-pope/round1/metrics.json) |
| 29 | VisPruner | [`0.1781/0.1879/7944.06`](VisPruner/results/M2/M2-VisPruner-29-aokvqa/round1/metrics.json) | [`0.7528/0.7255/7881.06`](VisPruner/results/M2/M2-VisPruner-29-nocaps/round1/metrics.json) | [`0.1471/0.1470/7881.06`](VisPruner/results/M2/M2-VisPruner-29-pope/round1/metrics.json) |

## A1 随机选择对照 · 7B

A1 为随机选择实验，旧编号为 A3。历史 A1 保留量消融的正式输出已归入 M1，附录以「M1（原 A1 保留量）」标注。FastV 在第 2 个 LLM 层用随机选择替代注意力 top-k；FasterVLM 和 VisPruner 在视觉编码后生成随机掩码，保留完整特征投影。保留量为 288、144、58、29 个 token，原策略复用对应 M1 结果，随机行使用 seed 1、2、3 的均值。FastV 的 NoCaps 无 KV cache，多步解码中随机选择器可能被多次调用，沿用历史随机组行为。288 档沿用历史批次，其中 POPE 的 FasterVLM 和 VisPruner 在相同种子下逐题预测一致。

2026-11-20 至 2026-11-22 完成补充批次 `20261120_000654`：3 种方法 × 3 个保留量（144、58、29）× 3 个数据集 × 3 个种子，共 27 组、81 次正式运行；于 2026-11-22 21:48:37 全部完成，退出码为 0。每轮先预热 5 条，再测量 A-OKVQA 全部 1,145 题、NoCaps 固定 seed 45 的同序 1,000 张图或 POPE 全部 8,910 题。平均耗时、中位耗时和峰值显存分别取三轮统计量的算术平均，中位耗时不是将三轮逐题数据合并后重新计算的中位数。[81 次逐轮汇总](analysis/tables/A1-all_methods_rounds.tsv)、[27 组均值汇总](analysis/tables/A1-all_methods_comparison.tsv)。

† FastV／NoCaps／144 token／seed2 已确认有其他计算进程并发；VisPruner／NoCaps／144 token／seed1 完成后发现其他进程，无法确认整轮独占。这两组均值包含对应轮次，标记所对应的平均／中位耗时仅作为本批次观测值，性能对照需在独占 GPU 条件下复测；质量分数按原始结果保留。显存仍统计本进程的 PyTorch 峰值已分配显存。

288 档中，A-OKVQA 原策略减随机均值分别为 FastV +1.83、FasterVLM +1.95、VisPruner +1.78 个百分点；NoCaps 对应差值为 +2.28、−0.06、−0.48 CIDEr 分。新增三个保留量下，FasterVLM 与 VisPruner 随机组的 NoCaps 和 POPE 质量均值相同。VisPruner 原策略在 POPE 的 144／58／29 档分别比随机均值高约 2.40／5.38／5.43 个 F1 分；FastV 的随机组在这三个 POPE 档位均高于其原策略。这些结果反映各实现中的选择策略差异，跨方法耗时还受缓存、注意力后端、运行批次及 GPU 共享情况影响。逐种子质量、耗时和显存见附录二、三。

### 表 5 · A1 随机选择对照的质量与中位耗时

| 保留 token | 方法 | V-AOKVQA | NoCaps | POPE |
| ---: | --- | ---: | ---: | ---: |
| 288 | FastV（原策略） | [`76.51/0.1893`](FastV/results/M1/M1-FastV-288-aokvqa) | [`99.43/3.0303`](FastV/results/M1/M1-FastV-288-nocaps) | [`82.64/0.1731`](FastV/results/M1/M1-FastV-288-pope) |
| 288 | FastV（随机均值） | [`74.67/0.1912`](FastV/results/A1/A1-FastV-288-aokvqa/summary.json) | [`97.15/3.0018`](FastV/results/A1/A1-FastV-288-nocaps/summary.json) | [`83.89/0.1674`](FastV/results/A1/A1-FastV-288-pope/summary.json) |
| 288 | FasterVLM（原策略） | [`76.59/0.1754`](FasterVLM/results/M1/M1-FasterVLM-288-aokvqa) | [`100.64/0.8075`](FasterVLM/results/M1/M1-FasterVLM-288-nocaps) | [`86.03/0.1637`](FasterVLM/results/M1/M1-FasterVLM-288-pope) |
| 288 | FasterVLM（随机均值） | [`74.64/0.1790`](FasterVLM/results/A1/A1-FasterVLM-288-aokvqa/summary.json) | [`100.71/0.7172`](FasterVLM/results/A1/A1-FasterVLM-288-nocaps/summary.json) | [`84.91/0.1575`](FasterVLM/results/A1/A1-FasterVLM-288-pope/summary.json) |
| 288 | VisPruner（原策略） | [`76.33/0.1899`](VisPruner/results/M1/M1-VisPruner-288-aokvqa) | [`100.22/0.7712`](VisPruner/results/M1/M1-VisPruner-288-nocaps) | [`86.53/0.1640`](VisPruner/results/M1/M1-VisPruner-288-pope) |
| 288 | VisPruner（随机均值） | [`74.56/0.1845`](VisPruner/results/A1/A1-VisPruner-288-aokvqa/summary.json) | [`100.71/0.7132`](VisPruner/results/A1/A1-VisPruner-288-nocaps/summary.json) | [`84.91/0.1571`](VisPruner/results/A1/A1-VisPruner-288-pope/summary.json) |
| 144 | FastV（原策略） | [`76.24/0.1336`](FastV/results/M1/M1-FastV-144-aokvqa/round1/metrics.json) | [`94.55/2.4829`](FastV/results/M1/M1-FastV-144-nocaps/round1/metrics.json) | [`74.18/0.1247`](FastV/results/M1/M1-FastV-144-pope/round1/metrics.json) |
| 144 | FastV（随机均值） | [`71.62/0.1300`](FastV/results/A1/A1-FastV-144-aokvqa/summary.json) | [`94.64/3.0332`](FastV/results/A1/A1-FastV-144-nocaps/summary.json)† | [`79.93/0.1248`](FastV/results/A1/A1-FastV-144-pope/summary.json) |
| 144 | FasterVLM（原策略） | [`76.24/0.1180`](FasterVLM/results/M1/M1-FasterVLM-144-aokvqa/round1/metrics.json) | [`98.84/0.7370`](FasterVLM/results/M1/M1-FasterVLM-144-nocaps/round1/metrics.json) | [`83.55/0.1156`](FasterVLM/results/M1/M1-FasterVLM-144-pope/round1/metrics.json) |
| 144 | FasterVLM（随机均值） | [`72.55/0.1166`](FasterVLM/results/A1/A1-FasterVLM-144-aokvqa/summary.json) | [`99.69/0.6533`](FasterVLM/results/A1/A1-FasterVLM-144-nocaps/summary.json) | [`82.36/0.1153`](FasterVLM/results/A1/A1-FasterVLM-144-pope/summary.json) |
| 144 | VisPruner（原策略） | [`75.11/0.1300`](VisPruner/results/M1/M1-VisPruner-144-aokvqa/round1/metrics.json) | [`97.22/0.7070`](VisPruner/results/M1/M1-VisPruner-144-nocaps/round1/metrics.json) | [`84.76/0.1257`](VisPruner/results/M1/M1-VisPruner-144-pope/round1/metrics.json) |
| 144 | VisPruner（随机均值） | [`72.61/0.1194`](VisPruner/results/A1/A1-VisPruner-144-aokvqa/summary.json) | [`99.69/0.7716`](VisPruner/results/A1/A1-VisPruner-144-nocaps/summary.json)† | [`82.36/0.1158`](VisPruner/results/A1/A1-VisPruner-144-pope/summary.json) |
| 58 | FastV（原策略） | [`70.83/0.1153`](FastV/results/M1/M1-FastV-58-aokvqa/round1/metrics.json) | [`76.07/1.9213`](FastV/results/M1/M1-FastV-58-nocaps/round1/metrics.json) | [`57.88/0.0954`](FastV/results/M1/M1-FastV-58-pope/round1/metrics.json) |
| 58 | FastV（随机均值） | [`66.70/0.1130`](FastV/results/A1/A1-FastV-58-aokvqa/summary.json) | [`85.35/1.6820`](FastV/results/A1/A1-FastV-58-nocaps/summary.json) | [`70.55/0.0953`](FastV/results/A1/A1-FastV-58-pope/summary.json) |
| 58 | FasterVLM（原策略） | [`73.45/0.0998`](FasterVLM/results/M1/M1-FasterVLM-58-aokvqa/round1/metrics.json) | [`87.53/0.7151`](FasterVLM/results/M1/M1-FasterVLM-58-nocaps/round1/metrics.json) | [`75.83/0.0853`](FasterVLM/results/M1/M1-FasterVLM-58-pope/round1/metrics.json) |
| 58 | FasterVLM（随机均值） | [`67.48/0.1001`](FasterVLM/results/A1/A1-FasterVLM-58-aokvqa/summary.json) | [`89.36/0.6519`](FasterVLM/results/A1/A1-FasterVLM-58-nocaps/summary.json) | [`74.68/0.0856`](FasterVLM/results/A1/A1-FasterVLM-58-pope/summary.json) |
| 58 | VisPruner（原策略） | [`72.75/0.1131`](VisPruner/results/M1/M1-VisPruner-58-aokvqa/round1/metrics.json) | [`89.42/0.7223`](VisPruner/results/M1/M1-VisPruner-58-nocaps/round1/metrics.json) | [`80.06/0.0962`](VisPruner/results/M1/M1-VisPruner-58-pope/round1/metrics.json) |
| 58 | VisPruner（随机均值） | [`67.45/0.1009`](VisPruner/results/A1/A1-VisPruner-58-aokvqa/summary.json) | [`89.36/0.6979`](VisPruner/results/A1/A1-VisPruner-58-nocaps/summary.json) | [`74.68/0.0856`](VisPruner/results/A1/A1-VisPruner-58-pope/summary.json) |
| 29 | FastV（原策略） | [`64.19/0.1196`](FastV/results/M1/M1-FastV-29-aokvqa/round1/metrics.json) | [`53.03/1.7875`](FastV/results/M1/M1-FastV-29-nocaps/round1/metrics.json) | [`36.26/0.0938`](FastV/results/M1/M1-FastV-29-pope/round1/metrics.json) |
| 29 | FastV（随机均值） | [`61.57/0.1177`](FastV/results/A1/A1-FastV-29-aokvqa/summary.json) | [`71.33/1.6675`](FastV/results/A1/A1-FastV-29-nocaps/summary.json) | [`59.30/0.0940`](FastV/results/A1/A1-FastV-29-pope/summary.json) |
| 29 | FasterVLM（原策略） | [`70.04/0.1050`](FasterVLM/results/M1/M1-FasterVLM-29-aokvqa/round1/metrics.json) | [`73.09/0.7386`](FasterVLM/results/M1/M1-FasterVLM-29-nocaps/round1/metrics.json) | [`67.29/0.0845`](FasterVLM/results/M1/M1-FasterVLM-29-pope/round1/metrics.json) |
| 29 | FasterVLM（随机均值） | [`62.30/0.1055`](FasterVLM/results/A1/A1-FasterVLM-29-aokvqa/summary.json) | [`77.62/0.6515`](FasterVLM/results/A1/A1-FasterVLM-29-nocaps/summary.json) | [`65.91/0.0842`](FasterVLM/results/A1/A1-FasterVLM-29-pope/summary.json) |
| 29 | VisPruner（原策略） | [`68.47/0.1182`](VisPruner/results/M1/M1-VisPruner-29-aokvqa/round1/metrics.json) | [`77.27/0.7463`](VisPruner/results/M1/M1-VisPruner-29-nocaps/round1/metrics.json) | [`71.34/0.0974`](VisPruner/results/M1/M1-VisPruner-29-pope/round1/metrics.json) |
| 29 | VisPruner（随机均值） | [`62.33/0.1062`](VisPruner/results/A1/A1-VisPruner-29-aokvqa/summary.json) | [`77.62/0.6005`](VisPruner/results/A1/A1-VisPruner-29-nocaps/summary.json) | [`65.91/0.0849`](VisPruner/results/A1/A1-VisPruner-29-pope/summary.json) |

### 表 6 · A1 随机选择对照的耗时与显存

| 保留 token | 方法 | V-AOKVQA | NoCaps | POPE |
| ---: | --- | ---: | ---: | ---: |
| 288 | FastV（原策略） | [`0.1877/0.1893/5285.96`](FastV/results/M1/M1-FastV-288-aokvqa) | [`3.1977/3.0303/5198.28`](FastV/results/M1/M1-FastV-288-nocaps) | [`0.1729/0.1731/4791.59`](FastV/results/M1/M1-FastV-288-pope) |
| 288 | FastV（随机均值） | [`0.1897/0.1912/5285.56`](FastV/results/A1/A1-FastV-288-aokvqa/summary.json) | [`3.1264/3.0018/5171.99`](FastV/results/A1/A1-FastV-288-nocaps/summary.json) | [`0.1677/0.1674/4791.59`](FastV/results/A1/A1-FastV-288-pope/summary.json) |
| 288 | FasterVLM（原策略） | [`0.1739/0.1754/4718.85`](FasterVLM/results/M1/M1-FasterVLM-288-aokvqa) | [`0.8320/0.8075/4784.66`](FasterVLM/results/M1/M1-FasterVLM-288-nocaps) | [`0.1634/0.1637/4700.17`](FasterVLM/results/M1/M1-FasterVLM-288-pope) |
| 288 | FasterVLM（随机均值） | [`0.1772/0.1790/4718.85`](FasterVLM/results/A1/A1-FasterVLM-288-aokvqa/summary.json) | [`0.7414/0.7172/4784.01`](FasterVLM/results/A1/A1-FasterVLM-288-nocaps/summary.json) | [`0.1573/0.1575/4700.17`](FasterVLM/results/A1/A1-FasterVLM-288-pope/summary.json) |
| 288 | VisPruner（原策略） | [`0.1885/0.1899/5057.06`](VisPruner/results/M1/M1-VisPruner-288-aokvqa) | [`0.8019/0.7712/4785.98`](VisPruner/results/M1/M1-VisPruner-288-nocaps) | [`0.1641/0.1640/4700.17`](VisPruner/results/M1/M1-VisPruner-288-pope) |
| 288 | VisPruner（随机均值） | [`0.1828/0.1845/5057.06`](VisPruner/results/A1/A1-VisPruner-288-aokvqa/summary.json) | [`0.7431/0.7132/4784.54`](VisPruner/results/A1/A1-VisPruner-288-nocaps/summary.json) | [`0.1569/0.1571/4700.17`](VisPruner/results/A1/A1-VisPruner-288-pope/summary.json) |
| 144 | FastV（原策略） | [`0.1343/0.1336/4908.38`](FastV/results/M1/M1-FastV-144-aokvqa/round1/metrics.json) | [`2.5479/2.4829/4828.47`](FastV/results/M1/M1-FastV-144-nocaps/round1/metrics.json) | [`0.1247/0.1247/4634.37`](FastV/results/M1/M1-FastV-144-pope/round1/metrics.json) |
| 144 | FastV（随机均值） | [`0.1309/0.1300/4908.38`](FastV/results/A1/A1-FastV-144-aokvqa/summary.json) | [`3.1215/3.0332/4831.87`](FastV/results/A1/A1-FastV-144-nocaps/summary.json)† | [`0.1247/0.1248/4634.37`](FastV/results/A1/A1-FastV-144-pope/summary.json) |
| 144 | FasterVLM（原策略） | [`0.1192/0.1180/4699.57`](FasterVLM/results/M1/M1-FasterVLM-144-aokvqa/round1/metrics.json) | [`0.7662/0.7370/4699.57`](FasterVLM/results/M1/M1-FasterVLM-144-nocaps/round1/metrics.json) | [`0.1157/0.1156/4699.57`](FasterVLM/results/M1/M1-FasterVLM-144-pope/round1/metrics.json) |
| 144 | FasterVLM（随机均值） | [`0.1175/0.1166/4699.57`](FasterVLM/results/A1/A1-FasterVLM-144-aokvqa/summary.json) | [`0.6741/0.6533/4699.57`](FasterVLM/results/A1/A1-FasterVLM-144-nocaps/summary.json) | [`0.1153/0.1153/4699.57`](FasterVLM/results/A1/A1-FasterVLM-144-pope/summary.json) |
| 144 | VisPruner（原策略） | [`0.1311/0.1300/4778.44`](VisPruner/results/M1/M1-VisPruner-144-aokvqa/round1/metrics.json) | [`0.7328/0.7070/4699.57`](VisPruner/results/M1/M1-VisPruner-144-nocaps/round1/metrics.json) | [`0.1259/0.1257/4699.57`](VisPruner/results/M1/M1-VisPruner-144-pope/round1/metrics.json) |
| 144 | VisPruner（随机均值） | [`0.1203/0.1194/4778.44`](VisPruner/results/A1/A1-VisPruner-144-aokvqa/summary.json) | [`0.7924/0.7716/4699.57`](VisPruner/results/A1/A1-VisPruner-144-nocaps/summary.json)† | [`0.1158/0.1158/4699.57`](VisPruner/results/A1/A1-VisPruner-144-pope/summary.json) |
| 58 | FastV（原策略） | [`0.1159/0.1153/4757.64`](FastV/results/M1/M1-FastV-58-aokvqa/round1/metrics.json) | [`2.0366/1.9213/4706.56`](FastV/results/M1/M1-FastV-58-nocaps/round1/metrics.json) | [`0.0958/0.0954/4580.17`](FastV/results/M1/M1-FastV-58-pope/round1/metrics.json) |
| 58 | FastV（随机均值） | [`0.1138/0.1130/4757.64`](FastV/results/A1/A1-FastV-58-aokvqa/summary.json) | [`1.7351/1.6820/4710.75`](FastV/results/A1/A1-FastV-58-nocaps/summary.json) | [`0.0953/0.0953/4580.17`](FastV/results/A1/A1-FastV-58-pope/summary.json) |
| 58 | FasterVLM（原策略） | [`0.1006/0.0998/4699.57`](FasterVLM/results/M1/M1-FasterVLM-58-aokvqa/round1/metrics.json) | [`0.7363/0.7151/4699.57`](FasterVLM/results/M1/M1-FasterVLM-58-nocaps/round1/metrics.json) | [`0.0855/0.0853/4699.57`](FasterVLM/results/M1/M1-FasterVLM-58-pope/round1/metrics.json) |
| 58 | FasterVLM（随机均值） | [`0.1008/0.1001/4699.57`](FasterVLM/results/A1/A1-FasterVLM-58-aokvqa/summary.json) | [`0.6757/0.6519/4699.57`](FasterVLM/results/A1/A1-FasterVLM-58-nocaps/summary.json) | [`0.0857/0.0856/4699.57`](FasterVLM/results/A1/A1-FasterVLM-58-pope/summary.json) |
| 58 | VisPruner（原策略） | [`0.1137/0.1131/4699.57`](VisPruner/results/M1/M1-VisPruner-58-aokvqa/round1/metrics.json) | [`0.7545/0.7223/4699.57`](VisPruner/results/M1/M1-VisPruner-58-nocaps/round1/metrics.json) | [`0.0963/0.0962/4699.57`](VisPruner/results/M1/M1-VisPruner-58-pope/round1/metrics.json) |
| 58 | VisPruner（随机均值） | [`0.1017/0.1009/4699.57`](VisPruner/results/A1/A1-VisPruner-58-aokvqa/summary.json) | [`0.7233/0.6979/4699.57`](VisPruner/results/A1/A1-VisPruner-58-nocaps/summary.json) | [`0.0857/0.0856/4699.57`](VisPruner/results/A1/A1-VisPruner-58-pope/summary.json) |
| 29 | FastV（原策略） | [`0.1142/0.1196/4723.34`](FastV/results/M1/M1-FastV-29-aokvqa/round1/metrics.json) | [`1.8391/1.7875/4676.30`](FastV/results/M1/M1-FastV-29-nocaps/round1/metrics.json) | [`0.0939/0.0938/4580.17`](FastV/results/M1/M1-FastV-29-pope/round1/metrics.json) |
| 29 | FastV（随机均值） | [`0.1128/0.1177/4721.12`](FastV/results/A1/A1-FastV-29-aokvqa/summary.json) | [`1.7077/1.6675/4676.08`](FastV/results/A1/A1-FastV-29-nocaps/summary.json) | [`0.0939/0.0940/4580.17`](FastV/results/A1/A1-FastV-29-pope/summary.json) |
| 29 | FasterVLM（原策略） | [`0.0998/0.1050/4699.57`](FasterVLM/results/M1/M1-FasterVLM-29-aokvqa/round1/metrics.json) | [`0.7647/0.7386/4699.57`](FasterVLM/results/M1/M1-FasterVLM-29-nocaps/round1/metrics.json) | [`0.0873/0.0845/4699.57`](FasterVLM/results/M1/M1-FasterVLM-29-pope/round1/metrics.json) |
| 29 | FasterVLM（随机均值） | [`0.0999/0.1055/4699.57`](FasterVLM/results/A1/A1-FasterVLM-29-aokvqa/summary.json) | [`0.6744/0.6515/4699.57`](FasterVLM/results/A1/A1-FasterVLM-29-nocaps/summary.json) | [`0.0842/0.0842/4699.57`](FasterVLM/results/A1/A1-FasterVLM-29-pope/summary.json) |
| 29 | VisPruner（原策略） | [`0.1129/0.1182/4699.57`](VisPruner/results/M1/M1-VisPruner-29-aokvqa/round1/metrics.json) | [`0.7701/0.7463/4699.57`](VisPruner/results/M1/M1-VisPruner-29-nocaps/round1/metrics.json) | [`0.1023/0.0974/4699.57`](VisPruner/results/M1/M1-VisPruner-29-pope/round1/metrics.json) |
| 29 | VisPruner（随机均值） | [`0.1007/0.1062/4699.57`](VisPruner/results/A1/A1-VisPruner-29-aokvqa/summary.json) | [`0.6246/0.6005/4699.57`](VisPruner/results/A1/A1-VisPruner-29-nocaps/summary.json) | [`0.0850/0.0849/4699.57`](VisPruner/results/A1/A1-VisPruner-29-pope/summary.json) |

## A2 裁剪层消融 · FastV · 7B

固定保留 288 个视觉 token，第一张表每格为 **质量／平均耗时**，第二张表每格为 **中位耗时／峰值显存**。V-AOKVQA 的质量为准确率（%），NoCaps 为 CIDEr × 100，POPE 为三组平均 F1 × 100。耗时单位为秒/样本，显存单位为 MiB。K=2 复用 M1，其中 V-AOKVQA 为三轮均值，NoCaps 和 POPE 各一轮；其余参数各一轮。

### 质量／平均耗时

| 参数 | V-AOKVQA | NoCaps | POPE |
| --- | --- | --- | --- |
| K=1 | [`75.46/0.1883`](FastV/results/A2/A2-FastV-K1-288-aokvqa/round1/metrics.json) | [`97.66/3.1190`](FastV/results/A2/A2-FastV-K1-288-nocaps/round1/metrics.json) | [`80.66/0.1664`](FastV/results/A2/A2-FastV-K1-288-pope/round1/metrics.json) |
| K=2 | [`76.51/0.1877`](FastV/results/M1/M1-FastV-288-aokvqa/round1/metrics.json) | [`99.43/3.1977`](FastV/results/M1/M1-FastV-288-nocaps/round1/metrics.json) | [`82.64/0.1729`](FastV/results/M1/M1-FastV-288-pope/round1/metrics.json) |
| K=3 | [`75.55/0.1912`](FastV/results/A2/A2-FastV-K3-288-aokvqa/round1/metrics.json) | [`98.71/3.2497`](FastV/results/A2/A2-FastV-K3-288-nocaps/round1/metrics.json) | [`83.67/0.1777`](FastV/results/A2/A2-FastV-K3-288-pope/round1/metrics.json) |
| K=5 | [`75.90/0.1957`](FastV/results/A2/A2-FastV-K5-288-aokvqa/round1/metrics.json) | [`100.11/3.2665`](FastV/results/A2/A2-FastV-K5-288-nocaps/round1/metrics.json) | [`84.30/0.1763`](FastV/results/A2/A2-FastV-K5-288-pope/round1/metrics.json) |

### 中位耗时／峰值显存

| 参数 | V-AOKVQA | NoCaps | POPE |
| --- | --- | --- | --- |
| K=1 | [`0.1899/5247.38`](FastV/results/A2/A2-FastV-K1-288-aokvqa/round1/metrics.json) | [`2.9946/5140.24`](FastV/results/A2/A2-FastV-K1-288-nocaps/round1/metrics.json) | [`0.1664/4773.59`](FastV/results/A2/A2-FastV-K1-288-pope/round1/metrics.json) |
| K=2 | [`0.1893/5285.96`](FastV/results/M1/M1-FastV-288-aokvqa/round1/metrics.json) | [`3.0303/5198.28`](FastV/results/M1/M1-FastV-288-nocaps/round1/metrics.json) | [`0.1731/4791.59`](FastV/results/M1/M1-FastV-288-pope/round1/metrics.json) |
| K=3 | [`0.1933/5324.06`](FastV/results/A2/A2-FastV-K3-288-aokvqa/round1/metrics.json) | [`3.1198/5234.11`](FastV/results/A2/A2-FastV-K3-288-nocaps/round1/metrics.json) | [`0.1719/4809.46`](FastV/results/A2/A2-FastV-K3-288-pope/round1/metrics.json) |
| K=5 | [`0.1973/5401.08`](FastV/results/A2/A2-FastV-K5-288-aokvqa/round1/metrics.json) | [`3.1174/5310.91`](FastV/results/A2/A2-FastV-K5-288-nocaps/round1/metrics.json) | [`0.1755/4844.39`](FastV/results/A2/A2-FastV-K5-288-pope/round1/metrics.json) |

## A3 重要 token 比例消融 · VisPruner · 7B

固定保留 288 个视觉 token，第一张表每格为 **质量／平均耗时**，第二张表每格为 **中位耗时／峰值显存**；单位同 A2。important_ratio=0.50 复用 M1，其中 V-AOKVQA 为三轮均值，NoCaps 和 POPE 各一轮；0.25 和 0.75 各一轮。旧编号为 A2，随机选择实验现归入 A1。POPE 的 Random、Popular、Adversarial 分组 F1 见表 7。

### 质量／平均耗时

| 参数 | V-AOKVQA | NoCaps | POPE |
| --- | --- | --- | --- |
| important_ratio=0.25 | [`75.90/0.1902`](VisPruner/results/A3/A3-VisPruner-r0.25-288-aokvqa/round1/metrics.json) | [`99.96/0.7977`](VisPruner/results/A3/A3-VisPruner-r0.25-288-nocaps/round1/metrics.json) | [`86.45/0.1653`](VisPruner/results/A3/A3-VisPruner-r0.25-288-pope/round1/metrics.json) |
| important_ratio=0.50 | [`76.33/0.1885`](VisPruner/results/M1/M1-VisPruner-288-aokvqa/round1/metrics.json) | [`100.22/0.8019`](VisPruner/results/M1/M1-VisPruner-288-nocaps/round1/metrics.json) | [`86.53/0.1641`](VisPruner/results/M1/M1-VisPruner-288-pope/round1/metrics.json) |
| important_ratio=0.75 | [`76.33/0.1921`](VisPruner/results/A3/A3-VisPruner-r0.75-288-aokvqa/round1/metrics.json) | [`99.64/0.8015`](VisPruner/results/A3/A3-VisPruner-r0.75-288-nocaps/round1/metrics.json) | [`86.04/0.1647`](VisPruner/results/A3/A3-VisPruner-r0.75-288-pope/round1/metrics.json) |

### 中位耗时／峰值显存

| 参数 | V-AOKVQA | NoCaps | POPE |
| --- | --- | --- | --- |
| important_ratio=0.25 | [`0.1920/5057.06`](VisPruner/results/A3/A3-VisPruner-r0.25-288-aokvqa/round1/metrics.json) | [`0.7752/4784.91`](VisPruner/results/A3/A3-VisPruner-r0.25-288-nocaps/round1/metrics.json) | [`0.1653/4700.17`](VisPruner/results/A3/A3-VisPruner-r0.25-288-pope/round1/metrics.json) |
| important_ratio=0.50 | [`0.1899/5057.06`](VisPruner/results/M1/M1-VisPruner-288-aokvqa/round1/metrics.json) | [`0.7712/4785.98`](VisPruner/results/M1/M1-VisPruner-288-nocaps/round1/metrics.json) | [`0.1640/4700.17`](VisPruner/results/M1/M1-VisPruner-288-pope/round1/metrics.json) |
| important_ratio=0.75 | [`0.1932/5057.06`](VisPruner/results/A3/A3-VisPruner-r0.75-288-aokvqa/round1/metrics.json) | [`0.7755/4784.91`](VisPruner/results/A3/A3-VisPruner-r0.75-288-nocaps/round1/metrics.json) | [`0.1650/4700.17`](VisPruner/results/A3/A3-VisPruner-r0.75-288-pope/round1/metrics.json) |

FasterVLM 默认设置参考 M1 的 [V-AOKVQA](FasterVLM/results/M1/M1-FasterVLM-288-aokvqa)、[NoCaps](FasterVLM/results/M1/M1-FasterVLM-288-nocaps) 和 [POPE](FasterVLM/results/M1/M1-FasterVLM-288-pope)。

## COCO POPE

正式批次 `20261113_140712` 于 2026-11-15 12:47:25 正常结束。46 轮完成 409,860 条正式预测，逐轮核对了 8,910 个题目 ID 及顺序，正式结果中无无效答案。M1 和 M2 采用首轮。A1 随机选择（旧 A3）的 FasterVLM seed 2 遇到 存储空间不足，采用整轮重跑后的结果。该批次的统计表和 A4 差值表见[总汇总目录](analysis/tables/pope)。

### 表 7 · POPE 分组 F1

F1 按 0–100 计。13B／144、58 token 的新增单轮结果来自批次 `20261126_154231`。A2 的 K=2、A3 的 important_ratio=0.50、A1 随机对照的原策略及 A4 未裁剪基线均引用 M1。历史 A1 保留量消融的结果已归入 M1。随机组在表中列三种子均值，新增 144／58／29 档随机均值来自补充批次；逐轮分数和计时见附录三。

| 实验 | 模型 | 保留 token | 方法 | 配置 | 轮数 | Random F1 | Popular F1 | Adversarial F1 | 平均 F1 |
| --- | --- | ---: | --- | --- | ---: | ---: | ---: | ---: | ---: |
| M1 | 7B | 576 | FastV | 未裁剪 | 1 | 87.43 | 85.86 | 83.93 | 85.74 |
| M1 | 7B | 288 | FastV | 原策略 | 1 | 83.66 | 83.00 | 81.25 | 82.64 |
| M1 | 7B | 288 | FasterVLM | 原策略 | 1 | 87.73 | 86.29 | 84.06 | 86.03 |
| M1 | 7B | 288 | VisPruner | 原策略 | 1 | 88.33 | 86.79 | 84.48 | 86.53 |
| M2 | 13B | 576 | FastV | 未裁剪 | 1 | 87.02 | 86.48 | 84.55 | 86.02 |
| M2 | 13B | 288 | FastV | 原策略 | 1 | 85.59 | 85.27 | 83.39 | 84.75 |
| M2 | 13B | 288 | FasterVLM | 原策略 | 1 | 87.00 | 86.29 | 84.16 | 85.81 |
| M2 | 13B | 288 | VisPruner | 原策略 | 1 | 87.00 | 86.26 | 84.13 | 85.79 |
| M2 | 13B | 144 | FastV | 原策略（补充批次） | 1 | 79.63 | 79.29 | 78.11 | 79.01 |
| M2 | 13B | 144 | FasterVLM | 原策略（补充批次） | 1 | 83.27 | 83.01 | 81.36 | 82.55 |
| M2 | 13B | 144 | VisPruner | 原策略（补充批次） | 1 | 84.42 | 83.78 | 81.88 | 83.36 |
| M2 | 13B | 58 | FastV | 原策略（补充批次） | 1 | 66.52 | 66.40 | 65.85 | 66.26 |
| M2 | 13B | 58 | FasterVLM | 原策略（补充批次） | 1 | 74.40 | 74.46 | 73.31 | 74.06 |
| M2 | 13B | 58 | VisPruner | 原策略（补充批次） | 1 | 78.25 | 78.10 | 76.57 | 77.64 |
| M1（原 A1） | 7B | 144 | FastV | 原策略 | 1 | 74.79 | 74.49 | 73.25 | 74.18 |
| M1（原 A1） | 7B | 144 | FasterVLM | 原策略 | 1 | 84.92 | 84.20 | 81.54 | 83.55 |
| M1（原 A1） | 7B | 144 | VisPruner | 原策略 | 1 | 86.46 | 85.27 | 82.54 | 84.76 |
| M1（原 A1） | 7B | 58 | FastV | 原策略 | 1 | 58.13 | 57.99 | 57.53 | 57.88 |
| M1（原 A1） | 7B | 58 | FasterVLM | 原策略 | 1 | 76.45 | 76.51 | 74.53 | 75.83 |
| M1（原 A1） | 7B | 58 | VisPruner | 原策略 | 1 | 81.14 | 80.74 | 78.30 | 80.06 |
| M1（原 A1） | 7B | 29 | FastV | 原策略 | 1 | 36.43 | 36.31 | 36.04 | 36.26 |
| M1（原 A1） | 7B | 29 | FasterVLM | 原策略 | 1 | 67.73 | 67.88 | 66.27 | 67.29 |
| M1（原 A1） | 7B | 29 | VisPruner | 原策略 | 1 | 72.29 | 72.08 | 69.67 | 71.34 |
| A2 | 7B | 288 | FastV | K=1 | 1 | 81.77 | 80.83 | 79.37 | 80.66 |
| A2 | 7B | 288 | FastV | K=3 | 1 | 84.79 | 83.96 | 82.27 | 83.67 |
| A2 | 7B | 288 | FastV | K=5 | 1 | 85.59 | 84.64 | 82.68 | 84.30 |
| A3 | 7B | 288 | VisPruner | 重要比例0.25 | 1 | 88.29 | 86.66 | 84.41 | 86.45 |
| A3 | 7B | 288 | VisPruner | 重要比例0.75 | 1 | 87.81 | 86.28 | 84.02 | 86.04 |
| A1 | 7B | 288 | FastV | 随机均值 | 3 | 85.19 | 84.27 | 82.20 | 83.89 |
| A1 | 7B | 288 | FasterVLM | 随机均值 | 3 | 86.61 | 85.41 | 82.73 | 84.91 |
| A1 | 7B | 288 | VisPruner | 随机均值 | 3 | 86.61 | 85.41 | 82.73 | 84.91 |
| A1 | 7B | 144 | FastV | 随机均值 | 3 | 81.15 | 80.18 | 78.46 | 79.93 |
| A1 | 7B | 144 | FasterVLM | 随机均值 | 3 | 83.78 | 82.98 | 80.31 | 82.36 |
| A1 | 7B | 144 | VisPruner | 随机均值 | 3 | 83.78 | 82.98 | 80.31 | 82.36 |
| A1 | 7B | 58 | FastV | 随机均值 | 3 | 71.82 | 70.92 | 68.93 | 70.55 |
| A1 | 7B | 58 | FasterVLM | 随机均值 | 3 | 76.27 | 75.16 | 72.61 | 74.68 |
| A1 | 7B | 58 | VisPruner | 随机均值 | 3 | 76.27 | 75.16 | 72.61 | 74.68 |
| A1 | 7B | 29 | FastV | 随机均值 | 3 | 60.42 | 58.48 | 58.99 | 59.30 |
| A1 | 7B | 29 | FasterVLM | 随机均值 | 3 | 67.36 | 65.46 | 64.91 | 65.91 |
| A1 | 7B | 29 | VisPruner | 随机均值 | 3 | 67.36 | 65.46 | 64.91 | 65.91 |

### A4 多样性选择 · 7B

本节统一列出 POPE 的分组 F1、均值、计时、显存和漏报/误报变化。64-token 批次每组为三轮或三个种子；58-token 批次每组仅一轮或 seed1。58-token 采用 20261116_155201_2401352 完整批次，已核对退出码 0 和六组正式输出。不同保留量分别对照。

策略名与归档目录一致。random 为全部随机，important 为全部重要 token，important-random 为一半重要、一半随机补齐，important-diversity 为一半重要、一半多样性。attention 表示原始注意力排序，FastV 在 K=2 的 LLM 层筛选，FasterVLM 根据视觉 [CLS] 注意力筛选。未裁剪基线复用 M1。

#### 分组 F1、耗时与显存

| 方法 | 选择策略 | 保留 token | 轮数/种子数 | Random F1 | Popular F1 | Adversarial F1 | 平均 F1 | 平均秒/题 | 中位秒/题 | 峰值 MiB | 来源 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FastV | 未裁剪基线（M1 复用） | 576 | 1 | 87.43 | 85.86 | 83.93 | 85.74 | 0.2191 | 0.2187 | 4530.17 | [结果](FastV/results/M1/M1-Baseline-576-pope/round1/metrics.json) |
| FastV | attention | 64 | 3 | 60.58 | 60.36 | 59.86 | 60.27 | 0.0963 | 0.0949 | 4580.17 | [结果](FastV/results/A4/A4-FastV-attention-64-pope/summary.json) |
| FasterVLM | attention | 64 | 3 | 77.13 | 77.13 | 75.23 | 76.49 | 0.0858 | 0.0856 | 4699.57 | [结果](FasterVLM/results/A4/A4-FasterVLM-attention-64-pope/summary.json) |
| VisPruner | important | 64 | 3 | 77.13 | 77.13 | 75.23 | 76.49 | 0.1088 | 0.1102 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-64-pope/summary.json) |
| VisPruner | important-diversity | 64 | 3 | 80.99 | 80.34 | 78.35 | 79.89 | 0.0968 | 0.0967 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-diversity-64-pope/summary.json) |
| VisPruner | important-random | 64 | 3 | 77.36 | 77.59 | 76.05 | 77.00 | 0.0852 | 0.0850 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-random-64-pope/summary.json) |
| FastV | random | 58 | 1 | 71.35 | 70.33 | 68.98 | 70.22 | 0.0948 | 0.0948 | 4580.17 | [结果](FastV/results/A4/A4-FastV-random-58-pope/summary.json) |
| FasterVLM | random | 58 | 1 | 75.87 | 75.10 | 72.89 | 74.62 | 0.0866 | 0.0865 | 4699.57 | [结果](FasterVLM/results/A4/A4-FasterVLM-random-58-pope/summary.json) |
| VisPruner | important | 58 | 1 | 76.45 | 76.51 | 74.53 | 75.83 | 0.0864 | 0.0864 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-58-pope/summary.json) |
| VisPruner | important-diversity | 58 | 1 | 81.14 | 80.74 | 78.30 | 80.06 | 0.0939 | 0.0940 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-diversity-58-pope/summary.json) |
| VisPruner | important-random | 58 | 1 | 76.60 | 76.43 | 74.91 | 75.98 | 0.0865 | 0.0865 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-random-58-pope/summary.json) |
| VisPruner | random | 58 | 1 | 75.87 | 75.10 | 72.89 | 74.62 | 0.0858 | 0.0860 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-random-58-pope/summary.json) |

#### 漏报与误报变化

下表为同一保留量的 VisPruner important-diversity 减相应对照，差值单位为百分点。R、P、A 对应 Random、Popular、Adversarial。64-token 原有对照值保持一致，58-token 的 F1 差值与原批次 diversity_deltas.tsv 一致，漏报和误报变化由各正式评分中的混淆矩阵计算。

| 保留 token | 对照方法 | 对照策略 | Δ平均 F1 | ΔRandom F1 | ΔPopular F1 | ΔAdversarial F1 | Δ漏报率（R / P / A） | Δ误报率（R / P / A） | 来源 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 64 | VisPruner | important | +3.40 | +3.87 | +3.21 | +3.12 | -5.53 / -5.53 / -5.53 | +0.21 / +1.60 / +1.80 | [完整组](VisPruner/results/A4/A4-VisPruner-important-diversity-64-pope/summary.json)、[对照](VisPruner/results/A4/A4-VisPruner-important-64-pope/summary.json) |
| 64 | VisPruner | important-random | +2.89 | +3.63 | +2.74 | +2.30 | -5.24 / -4.60 / -4.29 | +0.26 / +1.13 / +1.62 | [完整组](VisPruner/results/A4/A4-VisPruner-important-diversity-64-pope/summary.json)、[对照](VisPruner/results/A4/A4-VisPruner-important-random-64-pope/summary.json) |
| 58 | FastV | random | +9.84 | +9.79 | +10.40 | +9.32 | -13.80 / -14.60 / -14.33 | +1.28 / +1.27 / +3.07 | [完整组](VisPruner/results/A4/A4-VisPruner-important-diversity-58-pope/summary.json)、[对照](FastV/results/A4/A4-FastV-random-58-pope/summary.json) |
| 58 | FasterVLM | random | +5.44 | +5.27 | +5.64 | +5.41 | -7.53 / -8.07 / -8.60 | +0.35 / +0.40 / +1.73 | [完整组](VisPruner/results/A4/A4-VisPruner-important-diversity-58-pope/summary.json)、[对照](FasterVLM/results/A4/A4-FasterVLM-random-58-pope/summary.json) |
| 58 | VisPruner | important | +4.23 | +4.69 | +4.22 | +3.77 | -6.80 / -6.80 / -6.80 | +0.43 / +1.40 / +2.40 | [完整组](VisPruner/results/A4/A4-VisPruner-important-diversity-58-pope/summary.json)、[对照](VisPruner/results/A4/A4-VisPruner-important-58-pope/summary.json) |
| 58 | VisPruner | important-random | +4.08 | +4.54 | +4.31 | +3.39 | -6.60 / -6.67 / -6.00 | +0.43 / +1.00 / +1.93 | [完整组](VisPruner/results/A4/A4-VisPruner-important-diversity-58-pope/summary.json)、[对照](VisPruner/results/A4/A4-VisPruner-important-random-58-pope/summary.json) |
| 58 | VisPruner | random | +5.44 | +5.27 | +5.64 | +5.41 | -7.53 / -8.07 / -8.60 | +0.35 / +0.40 / +1.73 | [完整组](VisPruner/results/A4/A4-VisPruner-important-diversity-58-pope/summary.json)、[对照](VisPruner/results/A4/A4-VisPruner-random-58-pope/summary.json) |

FasterVLM attention-64 与 VisPruner important-64 的逐题预测一致。VisPruner important-64 三轮的平均耗时分别为 0.1561、0.0854、0.0849 秒/题，首轮较慢拉高了汇总均值。

#### 正式逐轮与种子结果

| 方法 | 选择策略 | 保留 token | 轮次/种子 | Random F1 | Popular F1 | Adversarial F1 | 平均 F1 | 平均秒/题 | 中位秒/题 | 峰值 MiB | 来源 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FastV | attention | 64 | round1 | 60.58 | 60.36 | 59.86 | 60.27 | 0.0982 | 0.0943 | 4580.17 | [结果](FastV/results/A4/A4-FastV-attention-64-pope/round1/metrics.json) |
| FastV | attention | 64 | round2 | 60.58 | 60.36 | 59.86 | 60.27 | 0.0958 | 0.0956 | 4580.17 | [结果](FastV/results/A4/A4-FastV-attention-64-pope/round2/metrics.json) |
| FastV | attention | 64 | round3 | 60.58 | 60.36 | 59.86 | 60.27 | 0.0949 | 0.0948 | 4580.17 | [结果](FastV/results/A4/A4-FastV-attention-64-pope/round3/metrics.json) |
| FasterVLM | attention | 64 | round1 | 77.13 | 77.13 | 75.23 | 76.49 | 0.0869 | 0.0864 | 4699.57 | [结果](FasterVLM/results/A4/A4-FasterVLM-attention-64-pope/round1/metrics.json) |
| FasterVLM | attention | 64 | round2 | 77.13 | 77.13 | 75.23 | 76.49 | 0.0851 | 0.0850 | 4699.57 | [结果](FasterVLM/results/A4/A4-FasterVLM-attention-64-pope/round2/metrics.json) |
| FasterVLM | attention | 64 | round3 | 77.13 | 77.13 | 75.23 | 76.49 | 0.0854 | 0.0853 | 4699.57 | [结果](FasterVLM/results/A4/A4-FasterVLM-attention-64-pope/round3/metrics.json) |
| VisPruner | important | 64 | round1 | 77.13 | 77.13 | 75.23 | 76.49 | 0.1561 | 0.1606 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-64-pope/round1/metrics.json) |
| VisPruner | important | 64 | round2 | 77.13 | 77.13 | 75.23 | 76.49 | 0.0854 | 0.0853 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-64-pope/round2/metrics.json) |
| VisPruner | important | 64 | round3 | 77.13 | 77.13 | 75.23 | 76.49 | 0.0849 | 0.0846 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-64-pope/round3/metrics.json) |
| VisPruner | important-diversity | 64 | round1 | 80.99 | 80.34 | 78.35 | 79.89 | 0.0974 | 0.0973 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-diversity-64-pope/round1/metrics.json) |
| VisPruner | important-diversity | 64 | round2 | 80.99 | 80.34 | 78.35 | 79.89 | 0.0966 | 0.0965 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-diversity-64-pope/round2/metrics.json) |
| VisPruner | important-diversity | 64 | round3 | 80.99 | 80.34 | 78.35 | 79.89 | 0.0965 | 0.0963 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-diversity-64-pope/round3/metrics.json) |
| VisPruner | important-random | 64 | seed1 | 77.33 | 76.94 | 75.85 | 76.71 | 0.0850 | 0.0846 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-random-64-pope/seed1/metrics.json) |
| VisPruner | important-random | 64 | seed2 | 77.99 | 78.45 | 76.21 | 77.55 | 0.0858 | 0.0858 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-random-64-pope/seed2/metrics.json) |
| VisPruner | important-random | 64 | seed3 | 76.76 | 77.40 | 76.09 | 76.75 | 0.0847 | 0.0845 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-random-64-pope/seed3/metrics.json) |
| FastV | random | 58 | seed1 | 71.35 | 70.33 | 68.98 | 70.22 | 0.0948 | 0.0948 | 4580.17 | [结果](FastV/results/A4/A4-FastV-random-58-pope/seed1/metrics.json) |
| FasterVLM | random | 58 | seed1 | 75.87 | 75.10 | 72.89 | 74.62 | 0.0866 | 0.0865 | 4699.57 | [结果](FasterVLM/results/A4/A4-FasterVLM-random-58-pope/seed1/metrics.json) |
| VisPruner | important | 58 | round1 | 76.45 | 76.51 | 74.53 | 75.83 | 0.0864 | 0.0864 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-58-pope/round1/metrics.json) |
| VisPruner | important-diversity | 58 | round1 | 81.14 | 80.74 | 78.30 | 80.06 | 0.0939 | 0.0940 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-diversity-58-pope/round1/metrics.json) |
| VisPruner | important-random | 58 | seed1 | 76.60 | 76.43 | 74.91 | 75.98 | 0.0865 | 0.0865 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-important-random-58-pope/seed1/metrics.json) |
| VisPruner | random | 58 | seed1 | 75.87 | 75.10 | 72.89 | 74.62 | 0.0858 | 0.0860 | 4699.57 | [结果](VisPruner/results/A4/A4-VisPruner-random-58-pope/seed1/metrics.json) |

58 个 Token 的 A4 为独立单轮实验，随机组只用 seed 1。A1 的随机对照取三个种子的均值，两者不能混用。

## 附录一 · 历史批次和精度对照

早期 FP32 视觉编码器实验、单独的精度小样本和 FastV mask 实验按原配置列出。破折号表示对应历史结果没有计时或显存统计。FastV 的 4,500 图全量结果使用 mask，正式三方法 NoCaps 对照使用固定 1,000 图子集并采用 in-place FastV。

| 数据集与设置 | 方法 | 样本 | 轮数 | 准确率 % 或 CIDEr × 100 | 平均秒/样本 | 峰值 MiB | 来源 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A-OKVQA · 7B · 288 · FP32 三轮 | FasterVLM | 1145 | 3 | 76.77 | 0.3034 | 5531.66 | [原始结果](FasterVLM/results/history/01-aokvqa.json) |
| A-OKVQA · 7B · 288 · FP32 初次单轮 | VisPruner | 1145 | 1 | 76.68 | 0.2851 | 5611.15 | [原始结果](VisPruner/results/history/02-aokvqa.json) |
| A-OKVQA · 7B · 288 · FP32 三轮 | VisPruner | 1145 | 3 | 76.68 | 0.2111 | 5611.15 | [原始结果](VisPruner/results/history/03-aokvqa.json) |
| A-OKVQA · 13B · 288 · FP32 三轮 | FasterVLM | 1145 | 3 | 80.52 | 0.3145 | 8730.57 | [原始结果](FasterVLM/results/history/04-aokvqa.json) |
| A-OKVQA · 7B · 144 · FP32 | FasterVLM | 1145 | 1 | 75.55 | 0.1420 | 5531.66 | [原始结果](FasterVLM/results/history/05-aokvqa.json) |
| A-OKVQA · 7B · 144 · FP32 | VisPruner | 1145 | 1 | 75.63 | 0.1536 | 5531.66 | [原始结果](VisPruner/results/history/06-aokvqa.json) |
| A-OKVQA · 7B · 58 · FP32 | FasterVLM | 1145 | 1 | 73.28 | 0.1246 | 5531.66 | [原始结果](FasterVLM/results/history/07-aokvqa.json) |
| A-OKVQA · 7B · 58 · FP32 | VisPruner | 1145 | 1 | 72.49 | 0.1367 | 5531.66 | [原始结果](VisPruner/results/history/08-aokvqa.json) |
| A-OKVQA · 7B · 29 · FP32 | FasterVLM | 1145 | 1 | 70.31 | 0.1242 | 5531.66 | [原始结果](FasterVLM/results/history/09-aokvqa.json) |
| A-OKVQA · 7B · 29 · FP32 | VisPruner | 1145 | 1 | 69.17 | 0.1353 | 5531.66 | [原始结果](VisPruner/results/history/10-aokvqa.json) |
| NoCaps · 7B · 288 · FP32／批次甲 | FasterVLM | 1000 | 1 | 100.50 | 1.0459 | 5531.66 | [原始结果](FasterVLM/results/history/11-nocaps.json) |
| NoCaps · 7B · 288 · FP32／批次乙 | FasterVLM | 1000 | 1 | 100.50 | 0.8802 | 5531.66 | [原始结果](FasterVLM/results/history/12-nocaps.json) |
| NoCaps · 13B · 288 · FP32／批次甲，依据启动记录 | FasterVLM | 1000 | 1 | 105.69 | 1.0184 | 8752.38 | [原始结果](FasterVLM/results/history/13-nocaps.json) |
| A-OKVQA · 7B · 288 · FP32 精度试跑 | VisPruner | 20 | 1 | 90.00 | 0.2175 | 5590.99 | [原始结果](VisPruner/results/history/14-aokvqa.json) |
| A-OKVQA · 7B · 288 · FP16 精度试跑 | VisPruner | 20 | 1 | 90.00 | 0.1862 | 5035.37 | [原始结果](VisPruner/results/history/15-aokvqa.json) |
| A-OKVQA · 7B · 576 · 早期基线 | FastV | 1145 | 1 | 75.55 | — | — | [原始结果](FastV/results/history/16-aokvqa.json) |
| A-OKVQA · 7B · 288 · 早期质量记录 | FastV | 1145 | 1 | 76.51 | — | — | [原始结果](FastV/results/history/17-aokvqa.json) |
| A-OKVQA · 7B · 288 · FP32 早期单轮 | FasterVLM | 1145 | 1 | 76.77 | 0.2615 | 5531.66 | [原始结果](FasterVLM/results/history/18-aokvqa.json) |
| NoCaps · 7B · 576 · 基线 · 验证集全量 | FastV | 4500 | 1 | 95.98 | — | — | [历史记录](FastV/results/history/19-nocaps.json) |
| NoCaps · 7B · 288 · FastV mask · 验证集全量 | FastV | 4500 | 1 | 95.48 | — | — | [历史记录](FastV/results/history/19-nocaps.json) |
| NoCaps · 7B · 576 · 基线 · seed 45 子集 | FastV | 1000 | 3 | 99.68 | — | — | [历史记录](FastV/results/history/21-nocaps.json) |
| NoCaps · 7B · 288 · FastV mask · seed 45 子集 | FastV | 1000 | 3 | 99.53 | — | — | [历史记录](FastV/results/history/21-nocaps.json) |

## 附录二 · A-OKVQA 与 NoCaps 正式逐轮记录

| 实验 | 方法 | 轮次／种子序号 | 样本 | 准确率 % 或 CIDEr × 100 | 平均秒/样本 | 中位秒/样本 | 峰值 MiB | 来源 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| M1 未裁剪基线 | FastV | 1 | 1145 | 75.55 | 0.2456 | 0.2455 | 6496.39 | [结果](FastV/results/M1/M1-Baseline-576-aokvqa/round1/metrics.json) |
| M1 未裁剪基线 | FastV | 2 | 1145 | 75.55 | 0.2457 | 0.2458 | 6496.39 | [结果](FastV/results/M1/M1-Baseline-576-aokvqa/round2/metrics.json) |
| M1 未裁剪基线 | FastV | 3 | 1145 | 75.55 | 0.2455 | 0.2455 | 6496.39 | [结果](FastV/results/M1/M1-Baseline-576-aokvqa/round3/metrics.json) |
| M1 FastV | FastV | 1 | 1145 | 76.51 | 0.1880 | 0.1894 | 5286.35 | [结果](FastV/results/M1/M1-FastV-288-aokvqa/round1/metrics.json) |
| M1 FastV | FastV | 2 | 1145 | 76.51 | 0.1876 | 0.1893 | 5285.16 | [结果](FastV/results/M1/M1-FastV-288-aokvqa/round2/metrics.json) |
| M1 FastV | FastV | 3 | 1145 | 76.51 | 0.1876 | 0.1890 | 5286.35 | [结果](FastV/results/M1/M1-FastV-288-aokvqa/round3/metrics.json) |
| M1 FasterVLM | FasterVLM | 1 | 1145 | 76.59 | 0.1739 | 0.1755 | 4718.85 | [结果](FasterVLM/results/M1/M1-FasterVLM-288-aokvqa/round1/metrics.json) |
| M1 FasterVLM | FasterVLM | 2 | 1145 | 76.59 | 0.1735 | 0.1749 | 4718.85 | [结果](FasterVLM/results/M1/M1-FasterVLM-288-aokvqa/round2/metrics.json) |
| M1 FasterVLM | FasterVLM | 3 | 1145 | 76.59 | 0.1742 | 0.1757 | 4718.85 | [结果](FasterVLM/results/M1/M1-FasterVLM-288-aokvqa/round3/metrics.json) |
| M1 VisPruner | VisPruner | 1 | 1145 | 76.33 | 0.1881 | 0.1897 | 5057.06 | [结果](VisPruner/results/M1/M1-VisPruner-288-aokvqa/round1/metrics.json) |
| M1 VisPruner | VisPruner | 2 | 1145 | 76.33 | 0.1886 | 0.1899 | 5057.06 | [结果](VisPruner/results/M1/M1-VisPruner-288-aokvqa/round2/metrics.json) |
| M1 VisPruner | VisPruner | 3 | 1145 | 76.33 | 0.1887 | 0.1901 | 5057.06 | [结果](VisPruner/results/M1/M1-VisPruner-288-aokvqa/round3/metrics.json) |
| M2 未裁剪基线 | FastV | 1 | 1145 | 81.57 | 0.4175 | 0.4181 | 10794.20 | [结果](FastV/results/M2/M2-Baseline-576-aokvqa/round1/metrics.json) |
| M2 未裁剪基线 | FastV | 2 | 1145 | 81.57 | 0.4186 | 0.4189 | 10794.20 | [结果](FastV/results/M2/M2-Baseline-576-aokvqa/round2/metrics.json) |
| M2 未裁剪基线 | FastV | 3 | 1145 | 81.57 | 0.4187 | 0.4190 | 10794.20 | [结果](FastV/results/M2/M2-Baseline-576-aokvqa/round3/metrics.json) |
| M2 FastV | FastV | 1 | 1145 | 81.05 | 0.3036 | 0.3066 | 8905.11 | [结果](FastV/results/M2/M2-FastV-288-aokvqa/round1/metrics.json) |
| M2 FastV | FastV | 2 | 1145 | 81.05 | 0.3038 | 0.3066 | 8905.11 | [结果](FastV/results/M2/M2-FastV-288-aokvqa/round2/metrics.json) |
| M2 FastV | FastV | 3 | 1145 | 81.05 | 0.3037 | 0.3067 | 8905.11 | [结果](FastV/results/M2/M2-FastV-288-aokvqa/round3/metrics.json) |
| M2 FasterVLM | FasterVLM | 1 | 1145 | 80.79 | 0.2844 | 0.2872 | 8073.05 | [结果](FasterVLM/results/M2/M2-FasterVLM-288-aokvqa/round1/metrics.json) |
| M2 FasterVLM | FasterVLM | 2 | 1145 | 80.79 | 0.2846 | 0.2873 | 8073.05 | [结果](FasterVLM/results/M2/M2-FasterVLM-288-aokvqa/round2/metrics.json) |
| M2 FasterVLM | FasterVLM | 3 | 1145 | 80.79 | 0.2843 | 0.2872 | 8073.05 | [结果](FasterVLM/results/M2/M2-FasterVLM-288-aokvqa/round3/metrics.json) |
| M2 VisPruner | VisPruner | 1 | 1145 | 80.52 | 0.3030 | 0.3061 | 8591.40 | [结果](VisPruner/results/M2/M2-VisPruner-288-aokvqa/round1/metrics.json) |
| M2 VisPruner | VisPruner | 2 | 1145 | 80.52 | 0.3040 | 0.3064 | 8591.40 | [结果](VisPruner/results/M2/M2-VisPruner-288-aokvqa/round2/metrics.json) |
| M2 VisPruner | VisPruner | 3 | 1145 | 80.52 | 0.3032 | 0.3061 | 8591.40 | [结果](VisPruner/results/M2/M2-VisPruner-288-aokvqa/round3/metrics.json) |
| M3 未裁剪基线 | FastV | 1 | 1000 | 99.68 | 4.1778 | 3.9768 | 4619.05 | [结果](FastV/results/M1/M1-Baseline-576-nocaps/round1/metrics.json) |
| M3 FastV | FastV | 1 | 1000 | 99.43 | 3.1977 | 3.0303 | 5198.28 | [结果](FastV/results/M1/M1-FastV-288-nocaps/round1/metrics.json) |
| M3 FasterVLM | FasterVLM | 1 | 1000 | 100.64 | 0.8320 | 0.8075 | 4784.66 | [结果](FasterVLM/results/M1/M1-FasterVLM-288-nocaps/round1/metrics.json) |
| M3 VisPruner | VisPruner | 1 | 1000 | 100.22 | 0.8019 | 0.7712 | 4785.98 | [结果](VisPruner/results/M1/M1-VisPruner-288-nocaps/round1/metrics.json) |
| M4 未裁剪基线 | FastV | 1 | 1000 | 106.66 | 6.8156 | 6.5983 | 7855.66 | [结果](FastV/results/M2/M2-Baseline-576-nocaps/round1/metrics.json) |
| M4 FastV | FastV | 1 | 1000 | 107.34 | 4.8162 | 4.6553 | 8716.45 | [结果](FastV/results/M2/M2-FastV-288-nocaps/round1/metrics.json) |
| M4 FasterVLM | FasterVLM | 1 | 1000 | 105.71 | 1.0717 | 1.0422 | 8161.28 | [结果](FasterVLM/results/M2/M2-FasterVLM-288-nocaps/round1/metrics.json) |
| M4 VisPruner | VisPruner | 1 | 1000 | 106.21 | 1.0356 | 1.0119 | 8166.90 | [结果](VisPruner/results/M2/M2-VisPruner-288-nocaps/round1/metrics.json) |
| A-OKVQA M1（原 A1 保留量） 144 token | FastV | 1 | 1145 | 76.24 | 0.1343 | 0.1336 | 4908.38 | [结果](FastV/results/M1/M1-FastV-144-aokvqa/round1/metrics.json) |
| A-OKVQA M1（原 A1 保留量） 144 token | FasterVLM | 1 | 1145 | 76.24 | 0.1192 | 0.1180 | 4699.57 | [结果](FasterVLM/results/M1/M1-FasterVLM-144-aokvqa/round1/metrics.json) |
| A-OKVQA M1（原 A1 保留量） 144 token | VisPruner | 1 | 1145 | 75.11 | 0.1311 | 0.1300 | 4778.44 | [结果](VisPruner/results/M1/M1-VisPruner-144-aokvqa/round1/metrics.json) |
| NoCaps M1（原 A1 保留量） 144 token | FastV | 1 | 1000 | 94.55 | 2.5479 | 2.4829 | 4828.47 | [结果](FastV/results/M1/M1-FastV-144-nocaps/round1/metrics.json) |
| NoCaps M1（原 A1 保留量） 144 token | FasterVLM | 1 | 1000 | 98.84 | 0.7662 | 0.7370 | 4699.57 | [结果](FasterVLM/results/M1/M1-FasterVLM-144-nocaps/round1/metrics.json) |
| NoCaps M1（原 A1 保留量） 144 token | VisPruner | 1 | 1000 | 97.22 | 0.7328 | 0.7070 | 4699.57 | [结果](VisPruner/results/M1/M1-VisPruner-144-nocaps/round1/metrics.json) |
| A-OKVQA M1（原 A1 保留量） 58 token | FastV | 1 | 1145 | 70.83 | 0.1159 | 0.1153 | 4757.64 | [结果](FastV/results/M1/M1-FastV-58-aokvqa/round1/metrics.json) |
| A-OKVQA M1（原 A1 保留量） 58 token | FasterVLM | 1 | 1145 | 73.45 | 0.1006 | 0.0998 | 4699.57 | [结果](FasterVLM/results/M1/M1-FasterVLM-58-aokvqa/round1/metrics.json) |
| A-OKVQA M1（原 A1 保留量） 58 token | VisPruner | 1 | 1145 | 72.75 | 0.1137 | 0.1131 | 4699.57 | [结果](VisPruner/results/M1/M1-VisPruner-58-aokvqa/round1/metrics.json) |
| NoCaps M1（原 A1 保留量） 58 token | FastV | 1 | 1000 | 76.07 | 2.0366 | 1.9213 | 4706.56 | [结果](FastV/results/M1/M1-FastV-58-nocaps/round1/metrics.json) |
| NoCaps M1（原 A1 保留量） 58 token | FasterVLM | 1 | 1000 | 87.53 | 0.7363 | 0.7151 | 4699.57 | [结果](FasterVLM/results/M1/M1-FasterVLM-58-nocaps/round1/metrics.json) |
| NoCaps M1（原 A1 保留量） 58 token | VisPruner | 1 | 1000 | 89.42 | 0.7545 | 0.7223 | 4699.57 | [结果](VisPruner/results/M1/M1-VisPruner-58-nocaps/round1/metrics.json) |
| A-OKVQA M1（原 A1 保留量） 29 token | FastV | 1 | 1145 | 64.19 | 0.1142 | 0.1196 | 4723.34 | [结果](FastV/results/M1/M1-FastV-29-aokvqa/round1/metrics.json) |
| A-OKVQA M1（原 A1 保留量） 29 token | FasterVLM | 1 | 1145 | 70.04 | 0.0998 | 0.1050 | 4699.57 | [结果](FasterVLM/results/M1/M1-FasterVLM-29-aokvqa/round1/metrics.json) |
| A-OKVQA M1（原 A1 保留量） 29 token | VisPruner | 1 | 1145 | 68.47 | 0.1129 | 0.1182 | 4699.57 | [结果](VisPruner/results/M1/M1-VisPruner-29-aokvqa/round1/metrics.json) |
| NoCaps M1（原 A1 保留量） 29 token | FastV | 1 | 1000 | 53.03 | 1.8391 | 1.7875 | 4676.30 | [结果](FastV/results/M1/M1-FastV-29-nocaps/round1/metrics.json) |
| NoCaps M1（原 A1 保留量） 29 token | FasterVLM | 1 | 1000 | 73.09 | 0.7647 | 0.7386 | 4699.57 | [结果](FasterVLM/results/M1/M1-FasterVLM-29-nocaps/round1/metrics.json) |
| NoCaps M1（原 A1 保留量） 29 token | VisPruner | 1 | 1000 | 77.27 | 0.7701 | 0.7463 | 4699.57 | [结果](VisPruner/results/M1/M1-VisPruner-29-nocaps/round1/metrics.json) |
| A-OKVQA A2 K=1 | FastV | 1 | 1145 | 75.46 | 0.1883 | 0.1899 | 5247.38 | [结果](FastV/results/A2/A2-FastV-K1-288-aokvqa/round1/metrics.json) |
| NoCaps A2 K=1 | FastV | 1 | 1000 | 97.66 | 3.1190 | 2.9946 | 5140.24 | [结果](FastV/results/A2/A2-FastV-K1-288-nocaps/round1/metrics.json) |
| A-OKVQA A2 K=3 | FastV | 1 | 1145 | 75.55 | 0.1912 | 0.1933 | 5324.06 | [结果](FastV/results/A2/A2-FastV-K3-288-aokvqa/round1/metrics.json) |
| NoCaps A2 K=3 | FastV | 1 | 1000 | 98.71 | 3.2497 | 3.1198 | 5234.11 | [结果](FastV/results/A2/A2-FastV-K3-288-nocaps/round1/metrics.json) |
| A-OKVQA A2 K=5 | FastV | 1 | 1145 | 75.90 | 0.1957 | 0.1973 | 5401.08 | [结果](FastV/results/A2/A2-FastV-K5-288-aokvqa/round1/metrics.json) |
| NoCaps A2 K=5 | FastV | 1 | 1000 | 100.11 | 3.2665 | 3.1174 | 5310.91 | [结果](FastV/results/A2/A2-FastV-K5-288-nocaps/round1/metrics.json) |
| A-OKVQA A2 重要比例 0.25 | VisPruner | 1 | 1145 | 75.90 | 0.1902 | 0.1920 | 5057.06 | [结果](VisPruner/results/A3/A3-VisPruner-r0.25-288-aokvqa/round1/metrics.json) |
| NoCaps A2 重要比例 0.25 | VisPruner | 1 | 1000 | 99.96 | 0.7977 | 0.7752 | 4784.91 | [结果](VisPruner/results/A3/A3-VisPruner-r0.25-288-nocaps/round1/metrics.json) |
| A-OKVQA A2 重要比例 0.75 | VisPruner | 1 | 1145 | 76.33 | 0.1921 | 0.1932 | 5057.06 | [结果](VisPruner/results/A3/A3-VisPruner-r0.75-288-aokvqa/round1/metrics.json) |
| NoCaps A2 重要比例 0.75 | VisPruner | 1 | 1000 | 99.64 | 0.8015 | 0.7755 | 4784.91 | [结果](VisPruner/results/A3/A3-VisPruner-r0.75-288-nocaps/round1/metrics.json) |
| A-OKVQA A1 随机 | FastV | 1 | 1145 | 74.93 | 0.1900 | 0.1914 | 5285.16 | [结果](FastV/results/A1/A1-FastV-288-aokvqa/seed1/metrics.json) |
| A-OKVQA A1 随机 | FastV | 2 | 1145 | 74.41 | 0.1886 | 0.1902 | 5285.16 | [结果](FastV/results/A1/A1-FastV-288-aokvqa/seed2/metrics.json) |
| A-OKVQA A1 随机 | FastV | 3 | 1145 | 74.67 | 0.1904 | 0.1919 | 5286.35 | [结果](FastV/results/A1/A1-FastV-288-aokvqa/seed3/metrics.json) |
| NoCaps A1 随机 | FastV | 1 | 1000 | 96.52 | 3.1253 | 2.9973 | 5176.26 | [结果](FastV/results/A1/A1-FastV-288-nocaps/seed1/metrics.json) |
| NoCaps A1 随机 | FastV | 2 | 1000 | 97.95 | 3.1057 | 2.9919 | 5167.04 | [结果](FastV/results/A1/A1-FastV-288-nocaps/seed2/metrics.json) |
| NoCaps A1 随机 | FastV | 3 | 1000 | 96.97 | 3.1480 | 3.0162 | 5172.67 | [结果](FastV/results/A1/A1-FastV-288-nocaps/seed3/metrics.json) |
| A-OKVQA A1 随机 | FasterVLM | 1 | 1145 | 74.67 | 0.1770 | 0.1786 | 4718.85 | [结果](FasterVLM/results/A1/A1-FasterVLM-288-aokvqa/seed1/metrics.json) |
| A-OKVQA A1 随机 | FasterVLM | 2 | 1145 | 74.85 | 0.1773 | 0.1791 | 4718.85 | [结果](FasterVLM/results/A1/A1-FasterVLM-288-aokvqa/seed2/metrics.json) |
| A-OKVQA A1 随机 | FasterVLM | 3 | 1145 | 74.41 | 0.1774 | 0.1792 | 4718.85 | [结果](FasterVLM/results/A1/A1-FasterVLM-288-aokvqa/seed3/metrics.json) |
| NoCaps A1 随机 | FasterVLM | 1 | 1000 | 100.75 | 0.7144 | 0.6900 | 4784.09 | [结果](FasterVLM/results/A1/A1-FasterVLM-288-nocaps/seed1/metrics.json) |
| NoCaps A1 随机 | FasterVLM | 2 | 1000 | 100.18 | 0.7075 | 0.6860 | 4784.16 | [结果](FasterVLM/results/A1/A1-FasterVLM-288-nocaps/seed2/metrics.json) |
| NoCaps A1 随机 | FasterVLM | 3 | 1000 | 101.19 | 0.8022 | 0.7756 | 4783.78 | [结果](FasterVLM/results/A1/A1-FasterVLM-288-nocaps/seed3/metrics.json) |
| A-OKVQA A1 随机 | VisPruner | 1 | 1145 | 74.59 | 0.1839 | 0.1854 | 5057.06 | [结果](VisPruner/results/A1/A1-VisPruner-288-aokvqa/seed1/metrics.json) |
| A-OKVQA A1 随机 | VisPruner | 2 | 1145 | 74.76 | 0.1822 | 0.1840 | 5057.06 | [结果](VisPruner/results/A1/A1-VisPruner-288-aokvqa/seed2/metrics.json) |
| A-OKVQA A1 随机 | VisPruner | 3 | 1145 | 74.32 | 0.1822 | 0.1840 | 5057.06 | [结果](VisPruner/results/A1/A1-VisPruner-288-aokvqa/seed3/metrics.json) |
| NoCaps A1 随机 | VisPruner | 1 | 1000 | 100.75 | 0.7372 | 0.7098 | 4784.56 | [结果](VisPruner/results/A1/A1-VisPruner-288-nocaps/seed1/metrics.json) |
| NoCaps A1 随机 | VisPruner | 2 | 1000 | 100.18 | 0.7162 | 0.6884 | 4784.81 | [结果](VisPruner/results/A1/A1-VisPruner-288-nocaps/seed2/metrics.json) |
| NoCaps A1 随机 | VisPruner | 3 | 1000 | 101.19 | 0.7759 | 0.7413 | 4784.24 | [结果](VisPruner/results/A1/A1-VisPruner-288-nocaps/seed3/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep144 | FastV | seed1 | 1145 | 72.31 | 0.1305 | 0.1298 | 4908.38 | [结果](FastV/results/A1/A1-FastV-144-aokvqa/seed1/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep144 | FastV | seed2 | 1145 | 71.44 | 0.1311 | 0.1302 | 4908.38 | [结果](FastV/results/A1/A1-FastV-144-aokvqa/seed2/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep144 | FastV | seed3 | 1145 | 71.09 | 0.1312 | 0.1302 | 4908.38 | [结果](FastV/results/A1/A1-FastV-144-aokvqa/seed3/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep144 | FasterVLM | seed1 | 1145 | 72.66 | 0.1174 | 0.1165 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-144-aokvqa/seed1/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep144 | FasterVLM | seed2 | 1145 | 73.01 | 0.1178 | 0.1169 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-144-aokvqa/seed2/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep144 | FasterVLM | seed3 | 1145 | 71.97 | 0.1174 | 0.1164 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-144-aokvqa/seed3/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep144 | VisPruner | seed1 | 1145 | 72.66 | 0.1201 | 0.1193 | 4778.44 | [结果](VisPruner/results/A1/A1-VisPruner-144-aokvqa/seed1/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep144 | VisPruner | seed2 | 1145 | 73.01 | 0.1203 | 0.1194 | 4778.44 | [结果](VisPruner/results/A1/A1-VisPruner-144-aokvqa/seed2/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep144 | VisPruner | seed3 | 1145 | 72.14 | 0.1206 | 0.1196 | 4778.44 | [结果](VisPruner/results/A1/A1-VisPruner-144-aokvqa/seed3/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep58 | FastV | seed1 | 1145 | 67.51 | 0.1141 | 0.1132 | 4757.64 | [结果](FastV/results/A1/A1-FastV-58-aokvqa/seed1/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep58 | FastV | seed2 | 1145 | 67.16 | 0.1134 | 0.1127 | 4757.64 | [结果](FastV/results/A1/A1-FastV-58-aokvqa/seed2/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep58 | FastV | seed3 | 1145 | 65.41 | 0.1138 | 0.1132 | 4757.64 | [结果](FastV/results/A1/A1-FastV-58-aokvqa/seed3/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep58 | FasterVLM | seed1 | 1145 | 67.69 | 0.1006 | 0.0999 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-58-aokvqa/seed1/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep58 | FasterVLM | seed2 | 1145 | 67.86 | 0.1009 | 0.1002 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-58-aokvqa/seed2/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep58 | FasterVLM | seed3 | 1145 | 66.90 | 0.1010 | 0.1002 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-58-aokvqa/seed3/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep58 | VisPruner | seed1 | 1145 | 67.77 | 0.1016 | 0.1008 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-58-aokvqa/seed1/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep58 | VisPruner | seed2 | 1145 | 67.86 | 0.1017 | 0.1009 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-58-aokvqa/seed2/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep58 | VisPruner | seed3 | 1145 | 66.72 | 0.1018 | 0.1010 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-58-aokvqa/seed3/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep29 | FastV | seed1 | 1145 | 62.18 | 0.1130 | 0.1177 | 4723.34 | [结果](FastV/results/A1/A1-FastV-29-aokvqa/seed1/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep29 | FastV | seed2 | 1145 | 61.66 | 0.1122 | 0.1171 | 4720.01 | [结果](FastV/results/A1/A1-FastV-29-aokvqa/seed2/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep29 | FastV | seed3 | 1145 | 60.87 | 0.1132 | 0.1183 | 4720.01 | [结果](FastV/results/A1/A1-FastV-29-aokvqa/seed3/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep29 | FasterVLM | seed1 | 1145 | 63.06 | 0.0999 | 0.1055 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-29-aokvqa/seed1/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep29 | FasterVLM | seed2 | 1145 | 62.36 | 0.0999 | 0.1055 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-29-aokvqa/seed2/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep29 | FasterVLM | seed3 | 1145 | 61.48 | 0.1000 | 0.1056 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-29-aokvqa/seed3/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep29 | VisPruner | seed1 | 1145 | 63.06 | 0.1008 | 0.1063 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-29-aokvqa/seed1/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep29 | VisPruner | seed2 | 1145 | 62.45 | 0.1006 | 0.1061 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-29-aokvqa/seed2/metrics.json) |
| A1 随机补充 · V-AOKVQA · keep29 | VisPruner | seed3 | 1145 | 61.48 | 0.1007 | 0.1062 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-29-aokvqa/seed3/metrics.json) |
| A1 随机补充 · NoCaps · keep144 | FastV | seed1 | 1000 | 93.30 | 2.3518 | 2.2744 | 4827.89 | [结果](FastV/results/A1/A1-FastV-144-nocaps/seed1/metrics.json) |
| A1 随机补充 · NoCaps · keep144 | FastV | seed2† | 1000 | 95.21 | 4.7705 | 4.6481 | 4828.73 | [结果](FastV/results/A1/A1-FastV-144-nocaps/seed2/metrics.json) |
| A1 随机补充 · NoCaps · keep144 | FastV | seed3 | 1000 | 95.40 | 2.2422 | 2.1771 | 4839.00 | [结果](FastV/results/A1/A1-FastV-144-nocaps/seed3/metrics.json) |
| A1 随机补充 · NoCaps · keep144 | FasterVLM | seed1 | 1000 | 99.45 | 0.6538 | 0.6303 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-144-nocaps/seed1/metrics.json) |
| A1 随机补充 · NoCaps · keep144 | FasterVLM | seed2 | 1000 | 100.77 | 0.6992 | 0.6818 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-144-nocaps/seed2/metrics.json) |
| A1 随机补充 · NoCaps · keep144 | FasterVLM | seed3 | 1000 | 98.85 | 0.6693 | 0.6477 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-144-nocaps/seed3/metrics.json) |
| A1 随机补充 · NoCaps · keep144 | VisPruner | seed1† | 1000 | 99.45 | 0.8059 | 0.7792 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-144-nocaps/seed1/metrics.json) |
| A1 随机补充 · NoCaps · keep144 | VisPruner | seed2 | 1000 | 100.77 | 0.7900 | 0.7745 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-144-nocaps/seed2/metrics.json) |
| A1 随机补充 · NoCaps · keep144 | VisPruner | seed3 | 1000 | 98.85 | 0.7811 | 0.7609 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-144-nocaps/seed3/metrics.json) |
| A1 随机补充 · NoCaps · keep58 | FastV | seed1 | 1000 | 86.27 | 1.7285 | 1.6742 | 4706.56 | [结果](FastV/results/A1/A1-FastV-58-nocaps/seed1/metrics.json) |
| A1 随机补充 · NoCaps · keep58 | FastV | seed2 | 1000 | 84.05 | 1.7434 | 1.6862 | 4719.12 | [结果](FastV/results/A1/A1-FastV-58-nocaps/seed2/metrics.json) |
| A1 随机补充 · NoCaps · keep58 | FastV | seed3 | 1000 | 85.72 | 1.7335 | 1.6855 | 4706.56 | [结果](FastV/results/A1/A1-FastV-58-nocaps/seed3/metrics.json) |
| A1 随机补充 · NoCaps · keep58 | FasterVLM | seed1 | 1000 | 89.64 | 0.6444 | 0.6202 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-58-nocaps/seed1/metrics.json) |
| A1 随机补充 · NoCaps · keep58 | FasterVLM | seed2 | 1000 | 90.02 | 0.6800 | 0.6559 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-58-nocaps/seed2/metrics.json) |
| A1 随机补充 · NoCaps · keep58 | FasterVLM | seed3 | 1000 | 88.44 | 0.7027 | 0.6796 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-58-nocaps/seed3/metrics.json) |
| A1 随机补充 · NoCaps · keep58 | VisPruner | seed1 | 1000 | 89.64 | 0.7359 | 0.6993 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-58-nocaps/seed1/metrics.json) |
| A1 随机补充 · NoCaps · keep58 | VisPruner | seed2 | 1000 | 90.02 | 0.7387 | 0.7231 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-58-nocaps/seed2/metrics.json) |
| A1 随机补充 · NoCaps · keep58 | VisPruner | seed3 | 1000 | 88.44 | 0.6951 | 0.6712 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-58-nocaps/seed3/metrics.json) |
| A1 随机补充 · NoCaps · keep29 | FastV | seed1 | 1000 | 70.99 | 1.7218 | 1.6733 | 4680.18 | [结果](FastV/results/A1/A1-FastV-29-nocaps/seed1/metrics.json) |
| A1 随机补充 · NoCaps · keep29 | FastV | seed2 | 1000 | 70.74 | 1.7160 | 1.6669 | 4676.30 | [结果](FastV/results/A1/A1-FastV-29-nocaps/seed2/metrics.json) |
| A1 随机补充 · NoCaps · keep29 | FastV | seed3 | 1000 | 72.25 | 1.6853 | 1.6622 | 4671.76 | [结果](FastV/results/A1/A1-FastV-29-nocaps/seed3/metrics.json) |
| A1 随机补充 · NoCaps · keep29 | FasterVLM | seed1 | 1000 | 76.93 | 0.6817 | 0.6601 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-29-nocaps/seed1/metrics.json) |
| A1 随机补充 · NoCaps · keep29 | FasterVLM | seed2 | 1000 | 78.62 | 0.6672 | 0.6438 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-29-nocaps/seed2/metrics.json) |
| A1 随机补充 · NoCaps · keep29 | FasterVLM | seed3 | 1000 | 77.29 | 0.6744 | 0.6506 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-29-nocaps/seed3/metrics.json) |
| A1 随机补充 · NoCaps · keep29 | VisPruner | seed1 | 1000 | 76.93 | 0.6264 | 0.5960 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-29-nocaps/seed1/metrics.json) |
| A1 随机补充 · NoCaps · keep29 | VisPruner | seed2 | 1000 | 78.62 | 0.6195 | 0.5908 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-29-nocaps/seed2/metrics.json) |
| A1 随机补充 · NoCaps · keep29 | VisPruner | seed3 | 1000 | 77.29 | 0.6280 | 0.6148 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-29-nocaps/seed3/metrics.json) |
| M2 补充 · V-AOKVQA · keep144 | FastV | round1‡ | 1145 | 80.61 | 0.2248 | 0.2239 | 8320.75 | [结果](FastV/results/M2/M2-FastV-144-aokvqa/round1/metrics.json) |
| M2 补充 · V-AOKVQA · keep144 | FasterVLM | round1‡ | 1145 | 80.00 | 0.2107 | 0.2097 | 7949.63 | [结果](FasterVLM/results/M2/M2-FasterVLM-144-aokvqa/round1/metrics.json) |
| M2 补充 · V-AOKVQA · keep144 | VisPruner | round1‡ | 1145 | 80.17 | 0.2263 | 0.2258 | 8172.34 | [结果](VisPruner/results/M2/M2-VisPruner-144-aokvqa/round1/metrics.json) |
| M2 补充 · V-AOKVQA · keep58 | FastV | round1‡ | 1145 | 74.76 | 0.1959 | 0.1959 | 8087.32 | [结果](FastV/results/M2/M2-FastV-58-aokvqa/round1/metrics.json) |
| M2 补充 · V-AOKVQA · keep58 | FasterVLM | round1‡ | 1145 | 77.73 | 0.1838 | 0.1831 | 7881.06 | [结果](FasterVLM/results/M2/M2-FasterVLM-58-aokvqa/round1/metrics.json) |
| M2 补充 · V-AOKVQA · keep58 | VisPruner | round1‡ | 1145 | 77.12 | 0.1961 | 0.1955 | 8006.50 | [结果](VisPruner/results/M2/M2-VisPruner-58-aokvqa/round1/metrics.json) |
| M2 补充 · NoCaps · keep144 | FastV | round1‡ | 1000 | 107.56 | 3.6144 | 3.5953 | 8209.75 | [结果](FastV/results/M2/M2-FastV-144-nocaps/round1/metrics.json) |
| M2 补充 · NoCaps · keep144 | FasterVLM | round1‡ | 1000 | 103.64 | 0.8615 | 0.8340 | 7962.60 | [结果](FasterVLM/results/M2/M2-FasterVLM-144-nocaps/round1/metrics.json) |
| M2 补充 · NoCaps · keep144 | VisPruner | round1‡ | 1000 | 102.78 | 0.8423 | 0.8286 | 7962.60 | [结果](VisPruner/results/M2/M2-VisPruner-144-nocaps/round1/metrics.json) |
| M2 补充 · NoCaps · keep58 | FastV | round1‡ | 1000 | 98.55 | 2.5325 | 2.4899 | 7998.54 | [结果](FastV/results/M2/M2-FastV-58-nocaps/round1/metrics.json) |
| M2 补充 · NoCaps · keep58 | FasterVLM | round1‡ | 1000 | 96.67 | 0.8644 | 0.8526 | 7881.06 | [结果](FasterVLM/results/M2/M2-FasterVLM-58-nocaps/round1/metrics.json) |
| M2 补充 · NoCaps · keep58 | VisPruner | round1‡ | 1000 | 95.65 | 0.8511 | 0.8157 | 7881.06 | [结果](VisPruner/results/M2/M2-VisPruner-58-nocaps/round1/metrics.json) |

## 附录三 · POPE 正式逐轮记录

| 实验 | 方法 | 配置 | 保留 | 轮次 | Random F1 | Popular F1 | Adversarial F1 | 平均 F1 | 平均秒/题 | 中位秒/题 | 峰值 MiB | 来源 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| M1 | FastV | 未裁剪基线 | 576 | round1 | 87.43 | 85.86 | 83.93 | 85.74 | 0.2191 | 0.2187 | 4530.17 | [结果](FastV/results/M1/M1-Baseline-576-pope/round1/metrics.json) |
| M1 | FastV | 原策略 | 288 | round1 | 83.66 | 83.00 | 81.25 | 82.64 | 0.1729 | 0.1731 | 4791.59 | [结果](FastV/results/M1/M1-FastV-288-pope/round1/metrics.json) |
| M1 | FasterVLM | 原策略 | 288 | round1 | 87.73 | 86.29 | 84.06 | 86.03 | 0.1634 | 0.1637 | 4700.17 | [结果](FasterVLM/results/M1/M1-FasterVLM-288-pope/round1/metrics.json) |
| M1 | VisPruner | 原策略 | 288 | round1 | 88.33 | 86.79 | 84.48 | 86.53 | 0.1641 | 0.1640 | 4700.17 | [结果](VisPruner/results/M1/M1-VisPruner-288-pope/round1/metrics.json) |
| M2 | FastV | 未裁剪基线 | 576 | round1 | 87.02 | 86.48 | 84.55 | 86.02 | 0.3775 | 0.3775 | 7772.89 | [结果](FastV/results/M2/M2-Baseline-576-pope/round1/metrics.json) |
| M2 | FastV | 原策略 | 288 | round1 | 85.59 | 85.27 | 83.39 | 84.75 | 0.2729 | 0.2737 | 8172.80 | [结果](FastV/results/M2/M2-FastV-288-pope/round1/metrics.json) |
| M2 | FasterVLM | 原策略 | 288 | round1 | 87.00 | 86.29 | 84.16 | 85.81 | 0.2574 | 0.2568 | 8021.23 | [结果](FasterVLM/results/M2/M2-FasterVLM-288-pope/round1/metrics.json) |
| M2 | VisPruner | 原策略 | 288 | round1 | 87.00 | 86.26 | 84.13 | 85.79 | 0.2645 | 0.2648 | 8021.23 | [结果](VisPruner/results/M2/M2-VisPruner-288-pope/round1/metrics.json) |
| M1（原 A1 保留量） | FastV | 原策略 | 144 | round1 | 74.79 | 74.49 | 73.25 | 74.18 | 0.1247 | 0.1247 | 4634.37 | [结果](FastV/results/M1/M1-FastV-144-pope/round1/metrics.json) |
| M1（原 A1 保留量） | FasterVLM | 原策略 | 144 | round1 | 84.92 | 84.20 | 81.54 | 83.55 | 0.1157 | 0.1156 | 4699.57 | [结果](FasterVLM/results/M1/M1-FasterVLM-144-pope/round1/metrics.json) |
| M1（原 A1 保留量） | VisPruner | 原策略 | 144 | round1 | 86.46 | 85.27 | 82.54 | 84.76 | 0.1259 | 0.1257 | 4699.57 | [结果](VisPruner/results/M1/M1-VisPruner-144-pope/round1/metrics.json) |
| M1（原 A1 保留量） | FastV | 原策略 | 58 | round1 | 58.13 | 57.99 | 57.53 | 57.88 | 0.0958 | 0.0954 | 4580.17 | [结果](FastV/results/M1/M1-FastV-58-pope/round1/metrics.json) |
| M1（原 A1 保留量） | FasterVLM | 原策略 | 58 | round1 | 76.45 | 76.51 | 74.53 | 75.83 | 0.0855 | 0.0853 | 4699.57 | [结果](FasterVLM/results/M1/M1-FasterVLM-58-pope/round1/metrics.json) |
| M1（原 A1 保留量） | VisPruner | 原策略 | 58 | round1 | 81.14 | 80.74 | 78.30 | 80.06 | 0.0963 | 0.0962 | 4699.57 | [结果](VisPruner/results/M1/M1-VisPruner-58-pope/round1/metrics.json) |
| M1（原 A1 保留量） | FastV | 原策略 | 29 | round1 | 36.43 | 36.31 | 36.04 | 36.26 | 0.0939 | 0.0938 | 4580.17 | [结果](FastV/results/M1/M1-FastV-29-pope/round1/metrics.json) |
| M1（原 A1 保留量） | FasterVLM | 原策略 | 29 | round1 | 67.73 | 67.88 | 66.27 | 67.29 | 0.0873 | 0.0845 | 4699.57 | [结果](FasterVLM/results/M1/M1-FasterVLM-29-pope/round1/metrics.json) |
| M1（原 A1 保留量） | VisPruner | 原策略 | 29 | round1 | 72.29 | 72.08 | 69.67 | 71.34 | 0.1023 | 0.0974 | 4699.57 | [结果](VisPruner/results/M1/M1-VisPruner-29-pope/round1/metrics.json) |
| A2 | FastV | K=1 | 288 | round1 | 81.77 | 80.83 | 79.37 | 80.66 | 0.1664 | 0.1664 | 4773.59 | [结果](FastV/results/A2/A2-FastV-K1-288-pope/round1/metrics.json) |
| A2 | FastV | K=3 | 288 | round1 | 84.79 | 83.96 | 82.27 | 83.67 | 0.1777 | 0.1719 | 4809.46 | [结果](FastV/results/A2/A2-FastV-K3-288-pope/round1/metrics.json) |
| A2 | FastV | K=5 | 288 | round1 | 85.59 | 84.64 | 82.68 | 84.30 | 0.1763 | 0.1755 | 4844.39 | [结果](FastV/results/A2/A2-FastV-K5-288-pope/round1/metrics.json) |
| A3 | VisPruner | 重要比例 0.25 | 288 | round1 | 88.29 | 86.66 | 84.41 | 86.45 | 0.1653 | 0.1653 | 4700.17 | [结果](VisPruner/results/A3/A3-VisPruner-r0.25-288-pope/round1/metrics.json) |
| A3 | VisPruner | 重要比例 0.75 | 288 | round1 | 87.81 | 86.28 | 84.02 | 86.04 | 0.1647 | 0.1650 | 4700.17 | [结果](VisPruner/results/A3/A3-VisPruner-r0.75-288-pope/round1/metrics.json) |
| A1 | FastV | 随机保留 | 288 | seed1 | 85.14 | 84.44 | 81.82 | 83.80 | 0.1677 | 0.1679 | 4791.59 | [结果](FastV/results/A1/A1-FastV-288-pope/seed1/metrics.json) |
| A1 | FastV | 随机保留 | 288 | seed2 | 85.23 | 84.08 | 82.18 | 83.83 | 0.1696 | 0.1684 | 4791.59 | [结果](FastV/results/A1/A1-FastV-288-pope/seed2/metrics.json) |
| A1 | FastV | 随机保留 | 288 | seed3 | 85.20 | 84.28 | 82.58 | 84.02 | 0.1657 | 0.1660 | 4791.59 | [结果](FastV/results/A1/A1-FastV-288-pope/seed3/metrics.json) |
| A1 | FasterVLM | 随机保留 | 288 | seed1 | 86.69 | 85.30 | 82.40 | 84.80 | 0.1590 | 0.1589 | 4700.17 | [结果](FasterVLM/results/A1/A1-FasterVLM-288-pope/seed1/metrics.json) |
| A1 | FasterVLM | 随机保留 | 288 | seed2 | 86.65 | 85.19 | 82.74 | 84.86 | 0.1564 | 0.1568 | 4700.17 | [结果](FasterVLM/results/A1/A1-FasterVLM-288-pope/seed2/metrics.json) |
| A1 | FasterVLM | 随机保留 | 288 | seed3 | 86.47 | 85.73 | 83.05 | 85.09 | 0.1564 | 0.1567 | 4700.17 | [结果](FasterVLM/results/A1/A1-FasterVLM-288-pope/seed3/metrics.json) |
| A1 | VisPruner | 随机保留 | 288 | seed1 | 86.69 | 85.30 | 82.40 | 84.80 | 0.1582 | 0.1585 | 4700.17 | [结果](VisPruner/results/A1/A1-VisPruner-288-pope/seed1/metrics.json) |
| A1 | VisPruner | 随机保留 | 288 | seed2 | 86.65 | 85.19 | 82.74 | 84.86 | 0.1567 | 0.1568 | 4700.17 | [结果](VisPruner/results/A1/A1-VisPruner-288-pope/seed2/metrics.json) |
| A1 | VisPruner | 随机保留 | 288 | seed3 | 86.47 | 85.73 | 83.05 | 85.09 | 0.1558 | 0.1560 | 4700.17 | [结果](VisPruner/results/A1/A1-VisPruner-288-pope/seed3/metrics.json) |
| A1 | FastV | 随机保留（补充批次） | 144 | seed1 | 81.54 | 79.98 | 78.35 | 79.96 | 0.1248 | 0.1249 | 4634.37 | [结果](FastV/results/A1/A1-FastV-144-pope/seed1/metrics.json) |
| A1 | FastV | 随机保留（补充批次） | 144 | seed2 | 81.07 | 80.43 | 78.64 | 80.04 | 0.1247 | 0.1247 | 4634.37 | [结果](FastV/results/A1/A1-FastV-144-pope/seed2/metrics.json) |
| A1 | FastV | 随机保留（补充批次） | 144 | seed3 | 80.84 | 80.14 | 78.41 | 79.80 | 0.1246 | 0.1247 | 4634.37 | [结果](FastV/results/A1/A1-FastV-144-pope/seed3/metrics.json) |
| A1 | FasterVLM | 随机保留（补充批次） | 144 | seed1 | 83.91 | 83.01 | 80.41 | 82.44 | 0.1149 | 0.1149 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-144-pope/seed1/metrics.json) |
| A1 | FasterVLM | 随机保留（补充批次） | 144 | seed2 | 83.97 | 82.93 | 80.28 | 82.39 | 0.1151 | 0.1152 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-144-pope/seed2/metrics.json) |
| A1 | FasterVLM | 随机保留（补充批次） | 144 | seed3 | 83.46 | 83.01 | 80.25 | 82.24 | 0.1158 | 0.1157 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-144-pope/seed3/metrics.json) |
| A1 | VisPruner | 随机保留（补充批次） | 144 | seed1 | 83.91 | 83.01 | 80.41 | 82.44 | 0.1160 | 0.1160 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-144-pope/seed1/metrics.json) |
| A1 | VisPruner | 随机保留（补充批次） | 144 | seed2 | 83.97 | 82.93 | 80.28 | 82.39 | 0.1156 | 0.1156 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-144-pope/seed2/metrics.json) |
| A1 | VisPruner | 随机保留（补充批次） | 144 | seed3 | 83.46 | 83.01 | 80.25 | 82.24 | 0.1158 | 0.1157 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-144-pope/seed3/metrics.json) |
| A1 | FastV | 随机保留（补充批次） | 58 | seed1 | 71.35 | 70.33 | 68.98 | 70.22 | 0.0956 | 0.0955 | 4580.17 | [结果](FastV/results/A1/A1-FastV-58-pope/seed1/metrics.json) |
| A1 | FastV | 随机保留（补充批次） | 58 | seed2 | 72.28 | 71.67 | 69.34 | 71.10 | 0.0953 | 0.0953 | 4580.17 | [结果](FastV/results/A1/A1-FastV-58-pope/seed2/metrics.json) |
| A1 | FastV | 随机保留（补充批次） | 58 | seed3 | 71.81 | 70.74 | 68.48 | 70.35 | 0.0951 | 0.0951 | 4580.17 | [结果](FastV/results/A1/A1-FastV-58-pope/seed3/metrics.json) |
| A1 | FasterVLM | 随机保留（补充批次） | 58 | seed1 | 75.87 | 75.10 | 72.89 | 74.62 | 0.0857 | 0.0856 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-58-pope/seed1/metrics.json) |
| A1 | FasterVLM | 随机保留（补充批次） | 58 | seed2 | 76.59 | 75.27 | 72.61 | 74.83 | 0.0856 | 0.0855 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-58-pope/seed2/metrics.json) |
| A1 | FasterVLM | 随机保留（补充批次） | 58 | seed3 | 76.34 | 75.12 | 72.33 | 74.59 | 0.0858 | 0.0857 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-58-pope/seed3/metrics.json) |
| A1 | VisPruner | 随机保留（补充批次） | 58 | seed1 | 75.87 | 75.10 | 72.89 | 74.62 | 0.0859 | 0.0858 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-58-pope/seed1/metrics.json) |
| A1 | VisPruner | 随机保留（补充批次） | 58 | seed2 | 76.59 | 75.27 | 72.61 | 74.83 | 0.0854 | 0.0853 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-58-pope/seed2/metrics.json) |
| A1 | VisPruner | 随机保留（补充批次） | 58 | seed3 | 76.34 | 75.12 | 72.33 | 74.59 | 0.0858 | 0.0857 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-58-pope/seed3/metrics.json) |
| A1 | FastV | 随机保留（补充批次） | 29 | seed1 | 58.78 | 57.14 | 58.39 | 58.10 | 0.0940 | 0.0940 | 4580.17 | [结果](FastV/results/A1/A1-FastV-29-pope/seed1/metrics.json) |
| A1 | FastV | 随机保留（补充批次） | 29 | seed2 | 60.82 | 60.10 | 58.55 | 59.82 | 0.0940 | 0.0940 | 4580.17 | [结果](FastV/results/A1/A1-FastV-29-pope/seed2/metrics.json) |
| A1 | FastV | 随机保留（补充批次） | 29 | seed3 | 61.65 | 58.20 | 60.03 | 59.96 | 0.0939 | 0.0939 | 4580.17 | [结果](FastV/results/A1/A1-FastV-29-pope/seed3/metrics.json) |
| A1 | FasterVLM | 随机保留（补充批次） | 29 | seed1 | 66.93 | 64.19 | 64.34 | 65.15 | 0.0837 | 0.0838 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-29-pope/seed1/metrics.json) |
| A1 | FasterVLM | 随机保留（补充批次） | 29 | seed2 | 68.34 | 66.12 | 64.94 | 66.47 | 0.0842 | 0.0842 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-29-pope/seed2/metrics.json) |
| A1 | FasterVLM | 随机保留（补充批次） | 29 | seed3 | 66.81 | 66.09 | 65.46 | 66.12 | 0.0846 | 0.0845 | 4699.57 | [结果](FasterVLM/results/A1/A1-FasterVLM-29-pope/seed3/metrics.json) |
| A1 | VisPruner | 随机保留（补充批次） | 29 | seed1 | 66.93 | 64.19 | 64.34 | 65.15 | 0.0852 | 0.0850 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-29-pope/seed1/metrics.json) |
| A1 | VisPruner | 随机保留（补充批次） | 29 | seed2 | 68.34 | 66.12 | 64.94 | 66.47 | 0.0849 | 0.0847 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-29-pope/seed2/metrics.json) |
| A1 | VisPruner | 随机保留（补充批次） | 29 | seed3 | 66.81 | 66.09 | 65.46 | 66.12 | 0.0849 | 0.0848 | 4699.57 | [结果](VisPruner/results/A1/A1-VisPruner-29-pope/seed3/metrics.json) |
| M2 | FastV | 原策略（13B 补充） | 144 | round1‡ | 79.63 | 79.29 | 78.11 | 79.01 | 0.2236 | 0.2205 | 7929.17 | [结果](FastV/results/M2/M2-FastV-144-pope/round1/metrics.json) |
| M2 | FasterVLM | 原策略（13B 补充） | 144 | round1‡ | 83.27 | 83.01 | 81.36 | 82.55 | 0.2047 | 0.2047 | 7894.95 | [结果](FasterVLM/results/M2/M2-FasterVLM-144-pope/round1/metrics.json) |
| M2 | VisPruner | 原策略（13B 补充） | 144 | round1‡ | 84.42 | 83.78 | 81.88 | 83.36 | 0.2148 | 0.2149 | 7894.95 | [结果](VisPruner/results/M2/M2-VisPruner-144-pope/round1/metrics.json) |
| M2 | FastV | 原策略（13B 补充） | 58 | round1‡ | 66.52 | 66.40 | 65.85 | 66.26 | 0.1594 | 0.1597 | 7851.62 | [结果](FastV/results/M2/M2-FastV-58-pope/round1/metrics.json) |
| M2 | FasterVLM | 原策略（13B 补充） | 58 | round1‡ | 74.40 | 74.46 | 73.31 | 74.06 | 0.1466 | 0.1464 | 7881.06 | [结果](FasterVLM/results/M2/M2-FasterVLM-58-pope/round1/metrics.json) |
| M2 | VisPruner | 原策略（13B 补充） | 58 | round1‡ | 78.25 | 78.10 | 76.57 | 77.64 | 0.1561 | 0.1563 | 7881.06 | [结果](VisPruner/results/M2/M2-VisPruner-58-pope/round1/metrics.json) |

## 原始记录

各方法的 results/ 按实验编号、配置和轮次保存统计结果。每轮的 metrics.json 合并同轮的评分、计时和选择参数，剔除设备标识、逐样本内容和重复记录。配置中的 case 使用整理后的编号。原始字段 experiment 可能保留早期编号，以目录为准。

方法入口及运行方式见 [FastV](FastV/README.md)、[FasterVLM](FasterVLM/README.md)、[VisPruner](VisPruner/README.md)。补充批次见 [A1 逐轮数据](analysis/tables/A1-all_methods_rounds.tsv)、[A1 三种子汇总](analysis/tables/A1-all_methods_comparison.tsv)、[M2 汇总](analysis/tables/M2-all_methods_comparison.tsv)。另有一项独立的 [NoCaps 200 图补充测速](analysis/nocaps_latency/README.md)，未混入主表。
