# 在仓库里调用剪辑技能

[项目技能入口](skills/smart-video-edit/SKILL.md) · [任务路由](../docs/ROUTES.md)

在 Codex 打开完整仓库，输入：

> 用 $smart-video-edit 检查本机能不能剪视频。只列缺项，不渲染。

[剪辑工作流](skills/smart-video-edit/SKILL.md)负责判断任务范围，[脚本](skills/smart-video-edit/scripts/workflow.py)负责把请求交给仓库里的执行器。

**这个目录不是独立安装包。** 如果希望在别的项目里调用，请按[跨项目调用](../docs/SUPPORT.md#跨项目调用)绑定已有仓库，或安装完整仓库。
