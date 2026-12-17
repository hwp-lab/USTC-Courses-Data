# 跨方法统计表

三张补充批次的 TSV 保留了原始精度和分组指标。对应配置与轮次见各方法的 experiments 目录。运行 [核验脚本](../verify.py) 可将三张表的评分、耗时和显存与归档逐轮记录比对。

| 文件 | 覆盖范围 |
| --- | --- |
| [A1 逐轮](A1-all_methods_rounds.tsv) | 144、58、29 个 Token，三种方法、三个任务、三个种子，共 81 轮 |
| [A1 汇总](A1-all_methods_comparison.tsv) | 以上各条件取三种子均值，共 27 组 |
| [M2 汇总](M2-all_methods_comparison.tsv) | 13B 保留 144 和 58 个 Token 的 18 组补测 |

[早期 POPE 表](pope) 保留原文件名。表内的 random、popular 和 adversarial 是三种负样本构造方式。只有条件字段中的 random 表示随机选取视觉 Token。

| 早期文件 | 当前归档 |
| --- | --- |
| [m1](pope/m1_comparison.tsv) 和 [m2](pope/m2_comparison.tsv) | 7B 与 13B 的首批基线和 288 Token 对照 |
| [a1](pope/a1_comparison.tsv) | M1 的保留量对照 |
| [a2](pope/a2_comparison.tsv) | A2 的 K 消融和 A3 的重要 Token 比例消融 |
| [a3](pope/a3_comparison.tsv) | A1 的 288 Token 随机对照 |
| [a4](pope/a4_comparison.tsv) 和 [差值](pope/a4_diversity_deltas.tsv) | A4 的 64 Token 实验 |

后续增加的 58 Token 多样性消融和其他批次见 [完整结果](../../results.md)。
