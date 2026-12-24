# 技能选择器中显示什么？

[全局入口配置](openai.yaml) · [项目入口配置](../.agents/skills/smart-video-edit/agents/openai.yaml)

[openai.yaml](openai.yaml) 定义了三个字段：

| 字段 | 用途 |
| --- | --- |
| `display_name` | 技能列表里的名称 |
| `short_description` | 选择技能时看到的简短说明 |
| `default_prompt` | 点击技能后给出的示例请求，不代表用户已同意渲染 |

这里是[整仓安装入口](../SKILL.md)的显示信息。仓库内调用时，对应文件在 [项目技能目录](../.agents/skills/smart-video-edit/agents/openai.yaml)。
