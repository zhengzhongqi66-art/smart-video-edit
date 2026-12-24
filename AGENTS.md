# 智能剪辑包装 · 协作约定

[环境检查](docs/SUPPORT.md) · [版本与交付测试](tests/README.md)

以中文和创作者沟通。先读[功能总览](README.md)、[任务路由](docs/ROUTES.md)、[数据字典](docs/DATA.md)、[剪辑流程](docs/WORKFLOW.md)和[项目技能](.agents/skills/smart-video-edit/SKILL.md)。当前目录是独立的剪辑项目，通过 Codex 对话协作，不需要其他工作台。首次使用先核验 scripts/check_support.py、director.cmd skill doctor；未经确认不要安装、上传素材或调用外部服务。

先确定交付范围、可用素材、准确项目与版本。只做策划时不渲染；参考与可剪素材分离，源文件只读。按人声、音乐连续性和重要留白选镜。优先复用模板、镜头库和组件，包装不遮挡关键信息。每次试剪通过 director.cmd render，回报准确版本、本地视频、改动、用量和缺项。收到时间点反馈，用用户看到的确切版本定位；另出新版，不覆盖旧工程。

代码修改后做相关单测、定向导出和 delivery verify。禁止提交本机配置、凭证、项目、客户素材、回执或额外案例，未经明确授权不发布。showcase 仅为公开展示，不作为新项目素材。
