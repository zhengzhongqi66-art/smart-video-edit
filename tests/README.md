# 按改动选择回归测试

[运行环境](../scripts/README.md) · [组件与测试范围](../components/README.md) · [交付检查入口](../src/delivery.py)

在仓库根目录使用通过[环境检查](../docs/SUPPORT.md)的 Python。以下为测试模块名：

| 改动 | 建议先跑 |
| --- | --- |
| 跨版本镜头分配与禁用区间 | `tests.test_shotpool` |
| 聚字、路径、谱带与同步表 | `tests.test_flow` |
| 原速优先、运动补帧与切点保护 | `tests.test_smoothness` |
| 技能安装、跨目录调用 | `tests.test_global_skill`、`tests.test_skill` |
| 字体、缺字和长文案 | `tests.test_typefaces`、`tests.test_long_copy` |
| 关键帧与素材驱动 | `tests.test_scene` 至 `tests.test_scene4` |
| 版本与交付 | `tests.test_revision`、`tests.test_delivery`、`tests.test_usage_receipt` |

例如：`python -B -X utf8 -m unittest -v tests.test_global_skill tests.test_typefaces`。完整回归使用 `python -B -X utf8 -m unittest discover -v`。

技术检查通过不等于画面已验收。涉及成片时还需按确切版本回看变化位置、确认原声连续。
