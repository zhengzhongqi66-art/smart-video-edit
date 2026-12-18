![Smart Video Edit · 智能剪辑包装](showcase/banner.svg)

![Windows x64 · 全局技能 · 8 款字体 · 150 个镜头](showcase/status.svg)

**在 Codex 里说怎么剪，在本机生成能继续改的工程。** 给它一条参考片、一组商品素材，或一段操作录屏。先看选镜和节奏，满意再试剪。想改第 6 秒，就回到你看到的那一版。

[看作品](#作品与案例)　·　[选镜头](docs/GALLERY.md)　·　[跑第一条样片](#第一条试剪)　·　**[项目路由](docs/ROUTES.md)**　·　**[数据说明](docs/DATA.md)**　·　[下载当前源码](https://github.com/zhengzhongqi66-art/smart-video-edit/archive/refs/heads/main.zip)

## 这次更新

| 想做什么 | 在 Codex 里这样说 |
| --- | --- |
| [一批素材剪多版](docs/WORKFLOW.md#镜头库与跨版本分配) | “这段口播要完整保留。先给我三种剪法，标出哪些镜头重复用了，暂时不出片。” |
| [做聚字与轨迹动效](docs/LIBRARY.md#flow通用动效与跟奏) | “只让标题从粒子中聚起来，别加调色，也别改原声。” |
| [检查变速和卡顿](docs/WORKFLOW.md#十二镜头选择补帧与流畅度回执) | “上一版第 6 秒像是停了一下。查一下用了哪个镜头、有没有补帧，先不要改。” |

## 先选使用方式

| 你现在的情况 | 下一步 |
| --- | --- |
| 只想看看能剪成什么样 | [看四条作品](#作品与案例) · [翻镜头图鉴](docs/GALLERY.md) |
| 想在任何项目里调用 | [安装全局技能](#全局安装) |
| 已下载完整仓库 | [绑定本机副本](docs/SUPPORT.md#跨项目调用)，保留原有工程 |
| 想直接做第一条视频 | [跑一条试剪](#第一条试剪) · [按问题找文档](docs/README.md) |

## 全局安装

**新用户**：把下面这句话发给 Codex（Windows x64）。要装的是仓库根目录，不是隐藏的技能子目录。

> 请用 $skill-installer 从 zhengzhongqi66-art/smart-video-edit 的 main 安装完整仓库为用户级技能，参数为 `--path . --name smart-video-edit --method download`。如果同名技能已存在先停下。按 docs/SUPPORT.md 自检，不自动安装依赖。

**已经下载完整仓库**：可让 Codex 运行 [用户级绑定](docs/SUPPORT.md#跨项目调用)，直接沿用本机工程和历史版本，无需重复下载。新会话中输入 `$smart-video-edit`；如果未刷新，重启 Codex。Windows 工具和 Python 依赖仍需就绪。

**旧版只装了技能子目录？** 先备份同名目录，核实没有工作数据再移出技能目录，按上面任选一种安装。不要覆盖既有工程。随仓库附带 [8 款 OFL 字体与许可](docs/LIBRARY.md#项目字体库)，无需系统安装。

## 作品与案例

### [开赛 · REDLINE　↗　17.21 秒，原声](showcase/redline.mp4)

[![开赛 · 赛车包装动态节选，点开听原声](showcase/redline-cut.gif)](showcase/redline.mp4)

**先听两台车各轰三次油门，再决定光效什么时候亮。** 前 3.5 秒，青、红斜杠交替响应低频。发令时，**GO!** 藏到车手身后；真正起步才放冲击环。到 15.4 秒，车顶和尾翼变成遮片，弯道收成一张还在运动的海报。

[看收尾定帧](showcase/redline.jpg) · 轮心、车灯和前景遮片由关键帧配合程序绘制。这是定制案例，只提供展示文件，不含原片和私人工程。

| [![暮金](showcase/amber.gif)](showcase/amber.mp4) | [![逐光](showcase/orbit.gif)](showcase/orbit.mp4) | [![循声](showcase/pulse.gif)](showcase/pulse.mp4) |
|:---|:---|:---|
| **[暮金 · 6.5 秒](showcase/amber.mp4)**　静音 | **[逐光 · 7 秒](showcase/orbit.mp4)**　静音 | **[循声 · 6 秒](showcase/pulse.mp4)**　有声 |
| 焦点从光环移向瓶身。看高光如何穿过前景粒子。[看定帧](showcase/amber.jpg) | 同一条路径控制描边和跟随。轨迹绕过星体，转到前景。[看定帧](showcase/orbit.jpg) | 唱片停住，音乐和三频图形继续走。[看定帧](showcase/pulse.jpg) |

动图无声。点图或片名打开压缩 MP4；浏览器未播放时可下载。后三条可用[内置示例](examples/README.md)从零生成，无需下载素材。

## 第一条试剪

全局安装后在任意工作区使用；也可直接用 Codex 打开整个仓库。按[环境说明](docs/SUPPORT.md)确认 Python 依赖、Node.js 和 FFmpeg / ffprobe 后直接说：

> 用 $smart-video-edit 检查环境。生成「循声」，给我视频、版号和耗时。再告诉我第 3.25 秒唱片为什么不动了。不要发布。

这个例子能同时验证渲染和回查：24 fps 下，3.25 秒是成片第 78 帧（从 0 开始），画面却在重复取源采样 84。声音用的仍是成片时钟。[看时间换算](docs/DATA.md#从一句反馈查到源帧)

<details>
<summary>维护者：在已配置解释器的 PowerShell 里复现</summary>

```powershell
& $env:H3_EDIT_PY -B -X utf8 scripts/check_support.py
.\director.cmd skill doctor
.\examples\preview.ps1 -Demo pulse
```

环境检查通过后再运行示例。若不使用 PowerShell 脚本，可[逐步执行](docs/SUPPORT.md#复现三条代码样片)。脚本创建独立工程，返回 movie 和 version，不替你确认发布。

</details>

## 换成自己的素材

| 在 Codex 里说 | 先交付什么 |
|---|---|
| **电商**　“第一条只用来对标，后面才是可剪素材。按原节奏找镜头，音乐别断。” | 参考拆解、候选镜头、缺口和声音衔接方案，不把参考片混进成片。 |
| **产品介绍**　“把成品放前面。切到 MV 制作和长视频对口型之前，各给一个转场。” | 排出案例顺序，标出类型提示和转场位置。 |
| **操作教学**　“先展示结果，再带着做一次。输入框要看得清，密钥不能露。” | 核对结果、操作和停留时间，标明需遮挡的位置，先看策划。 |
| **原片包装**　“第 6 秒把字移到人物身后，别动其他段落和原声。” | 核对版号和时间点，定位图层，再按授权另出局部对照。 |

[任务路由](docs/ROUTES.md)说明每一步由谁执行、什么时候停。[数据字典](docs/DATA.md)说明工作稿、素材锁、版本快照、回执和用量如何关联。两份表也是技能实际查询的索引：可以直接问“只查试剪入口”或“smoothness.json 记录了什么”。

## 镜头与包装

[开场与品牌 · 11](docs/GALLERY.md#开场与品牌)　/　[摄影机运动 · 13](docs/GALLERY.md#摄影机运动)　/　[转场 · 19](docs/GALLERY.md#转场)　/　[动态字体 · 25](docs/GALLERY.md#动态字体)　/　[UI 入场 · 22](docs/GALLERY.md#ui-入场)

[交互演示 · 13](docs/GALLERY.md#交互演示)　/　[数据可视化 · 9](docs/GALLERY.md#数据可视化)　/　[光效与强调 · 23](docs/GALLERY.md#光效与强调)　/　[节奏设计 · 8](docs/GALLERY.md#节奏设计)　/　[片尾 · 7](docs/GALLERY.md#片尾)

[看全部取样图](docs/GALLERY.md) · [查 150 个效果的时长和输入](docs/LIBRARY.md#镜头库索引) · [选 3 种片型](templates/README.md) · [搭配 6 套风格、6 套动效和 7 套配方](library/README.md)

<details>
<summary>展开查看 20 项动画能力和适用边界</summary>

| 用途 | 组件能力 | 适用边界 |
|---|---|---|
| 编排一组联动标题 | 关键帧、图层变换、多图层编排、属性绑定与表达式 | 用共享控制值联动，不执行任意脚本。 |
| 做一条会跟随的轨迹 | 弹簧运动、路径动画、文字动画、SVG 矢量动画 | 支持受限路径子集，不是完整 SVG 浏览器。 |
| 让文字从前景后面出现 | 动态遮罩、混合模式、效果堆栈、光照与辉光 | 遮罩需要几何范围或关键帧，不是自动抠像。 |
| 给平面画面加空间 | 2.5D 透视、景深与镜头、运动模糊、粒子系统 | 用平面和焦距组织空间，不是通用三维建模。 |
| 让素材带动图形 | 运动跟踪、音频驱动、数据动画、时间重映射 | 跟踪需指定区域，变速针对无声画面，声音独立处理。 |

[参数、样例和限制](docs/LIBRARY.md#场景动画) · [组件来源与声明](components/SOURCES.md)

</details>

## 工程导航

**Codex** 负责理解内容、策划与选择；**本机** 按工程数据剪辑、合成、校验并记录用量。已知的执行耗时与资源消耗可回查，未知的 Token 和费用不估算。

| 要找什么 | 从这里进入 |
|---|---|
| 对话入口与执行顺序 | [项目技能](.agents/skills/smart-video-edit/SKILL.md) → [项目路由与调用图](docs/ROUTES.md#调用关系) → [工作流](docs/WORKFLOW.md) |
| 策划、分镜与修改 | [实操手册](docs/GUIDE.md) · [分镜](docs/STORYBOARD.md) · [数据字典](docs/DATA.md) |
| 执行器与合成 | [director.cmd](director.cmd) → [src](src/) · [components](components/) · [依赖版本](requirements.txt) |
| 验证与维护 | [测试](tests/) · [检查与图鉴脚本](scripts/) · [复现实例](examples/README.md) · [协作约定](AGENTS.md) |

**v0.1.0 内测范围**　横竖 1080p，24 / 25 / 30 fps。输出视频和本地工程，不导出剪映原生草稿。默认人工审片。执行器不自带本地模型，不上传素材到在线渲染服务。

**后续验证**　用更多不同来源的教学录屏和电商参考片，检查读屏时间、连续音轨和局部复剪。剪映版本兼容另行验证，不计入本版能力。

本文档对应 **main**。[v0.1.0 首发包](https://github.com/zhengzhongqi66-art/smart-video-edit/releases/tag/v0.1.0)保留原目录；要使用新路由、图鉴和示例，请下载当前源码。第三方许可只适用于对应代码，展示作品与素材不随代码另行授权。
