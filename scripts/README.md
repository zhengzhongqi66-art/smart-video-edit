# 环境检查与用户入口

[只读环境检查](check_support.py) · [全局绑定工具](global_skill.py) · [运行环境说明](../docs/SUPPORT.md)

已有完整仓库时，可以让 Codex 在仓库根目录代为执行下列操作。使用配置好依赖的 Python。

| 目的 | 脚本与参数 | 结果 |
| --- | --- | --- |
| 检查依赖 | `python scripts/check_support.py` | 查看 `supported_profile` 和每一项检查结果，不自动安装 |
| 绑定本机仓库 | `python scripts/global_skill.py install` | 创建用户级入口，不搬迁项目；遇到同名冲突则停止 |
| 查看绑定 | `python scripts/global_skill.py check` | 核对当前入口是否指向这份仓库 |
| 解除绑定 | `python scripts/global_skill.py remove` | 只移除本脚本生成且未被改动的入口 |

如果安装的是完整仓库而非绑定入口，请勿用上述 remove 卸载。先看[安装和回退说明](../docs/SUPPORT.md#跨项目调用)。
