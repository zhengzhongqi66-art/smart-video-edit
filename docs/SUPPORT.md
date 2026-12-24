# v0.4.2 内测 · 支持范围与复现

## 版本与升级

- **软件版本**：[VERSION](../VERSION) 标识当前执行器版本。需要复现这次更新时使用 [v0.4.2 源码](https://github.com/zhengzhongqi66-art/smart-video-edit/archive/refs/tags/v0.4.2.zip)；按首页从 main 安装会取得该分支当时的内容。
- **从旧版升级**：先保留原目录，备份源媒体、工程和[本机记录](DATA.md#迁移与隐私)。将完整新版放入单独目录，在该目录验证环境和内置样片。若全局入口仍指向旧副本，按下方绑定说明切换，避免两个同名入口。不要用新源码覆盖现有工程。
- **确认用对了副本**：让 Codex 核对实际调用的执行器目录和环境检查结果。`scripts/check_support.py` 的 `version` 应为 `0.4.2`。成片版本号用于查找某次试剪，不随软件升级变化；旧版成片没有流畅度报告时，不要当作零报警。

[首页功能介绍](../README.md#功能与路由) · [环境检查](#环境) · [跨项目调用](#跨项目调用) · [数据与回退](#数据与回退)

## 环境

| 项目 | 本次检查环境 | 用途 |
| --- | --- | --- |
| Windows x64 / CPython | 3.13.11，64 位 | 本版以 Windows 路径、字体与 .cmd 入口为准。其他平台未验证。 |
| Python 包 | [requirements.txt](../requirements.txt) | 六项直接依赖及三个间接依赖，逐项固定本次环境版本。 |
| FFmpeg / ffprobe | 9.0.2，含 libx264 与 AAC 编码器 | 读写媒体、合成、验收；两个可执行文件均需在 PATH。 |
| Node.js | 26.13.0 | 运行内置数值函数，无需 npm install、浏览器或 Remotion。 |
| 字体 | 主流程优先系统 Noto Sans SC，缺失则读内置版 | 另附七款 OFL 字体。独立旧预设可能仍需其指定系统字体。 |
| Codex | 用户级安装或打开完整仓库 | 全局入口与项目入口使用同一套工作流。 |

这些是验证组合，不表示最低版本。包内不分发 Python、Node、FFmpeg、环境目录或模型。SoundFile 需要 libsndfile；引导检查会尝试实际读取支持的音频格式。旧基准导入和专用预设依赖各自已授权的私有工程，不是开箱样片。

## 跨项目调用

两种全局安装方式只选一种，避免同名入口。账号范围而非系统级安装，不改变 Windows PATH 或系统字体。

- **新用户**：按[首页](../README.md#全局安装)用 Codex 的 skill-installer 安装根目录。安装后在技能根目录检查 SKILL.md、director.cmd、src、components、library 和 .agents 是否齐全。工程、环境、票据也在该目录，升级或卸载前必须单独备份。
- **已有完整副本**：把仓库放在固定的可写短路径，在仓库根目录让 Codex 用已有 Python 执行 `python -B scripts/global_skill.py install`，在 CODEX_HOME/skills（默认 ~/.codex/skills）生成指向该副本的入口。重复绑定同一路径不写入；不同内容拒绝覆盖。用 check 查看绑定，remove 只移除未改动的入口，不删除仓库和工程。移动仓库前先解除绑定。若有旧版同名文件或内容经过修改，先核对并移到技能目录外留底。
- **不全局安装**：直接打开完整仓库，使用项目入口。不要将 .agents/skills/smart-video-edit 单独复制到用户目录。

开新会话验证：在另一目录说“用 $smart-video-edit 检查环境，并用‘校园手记’对照可用字体，不渲染”。未出现时重启 Codex，检查是否存在同名技能。先把相对素材路径按调用方目录解析。执行器必须有写入工程的权限；全局可发现不等于获得跨工作区授权。

## 可选能力

- **恒速变速**：需要 FFmpeg 的 `minterpolate` 滤镜。可用 `ffmpeg -hide_banner -h filter=minterpolate` 检查。合成使用 CPU，不需要下载补帧模型。
- **演奏跟谱**：只有读取 MIDI 才需要可选的 `mido`。已有校准表可以直接导入；普通标题、轨迹和镜头分配无需该依赖。基础环境检查通过不表示已核准谱源或同步点。

## 先检查，后运行

解压到独立短路径，在仓库根目录使用 PowerShell。下列环境创建和下载依赖命令仅供需要搭建环境的人选择，执行器不会自动安装。已配置好环境可跳过。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

指定同一个已配置的解释器，再运行检查。用其他解释器时替换首行路径即可。

```powershell
$env:H3_EDIT_PY = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $env:H3_EDIT_PY -B -X utf8 scripts/check_support.py
.\director.cmd skill doctor
```

第一步只读检查版本、工具、字体、原生模块和技能文件；第二步调用数值桥与镜头库。分别查看 supported_profile 和 ready。入口查找顺序：H3_EDIT_PY、.local/python.txt、.venv、PATH。若改用新开的 Codex 会话，确认其解释器路径与自检相同。

## 复现三条代码样片

在已经通过检查的环境中运行。项目 ID 是新建示例，不允许覆盖已有工程。内测样片非商用素材库。

```powershell
.\director.cmd skill scene --project exampleAmber --preset amber
.\director.cmd render exampleAmber
.\director.cmd skill scene --project exampleOrbit --preset orbit
.\director.cmd render exampleOrbit
.\director.cmd skill drive demo --project examplePulse
.\director.cmd render examplePulse
```

渲染会返回版本号和本地 MP4。以下示例将 VERSION_ID 替换为本次 examplePulse 实际返回的版本号，不能用其他工程的版本号。

```powershell
.\director.cmd delivery verify examplePulse VERSION_ID
.\director.cmd skill locate examplePulse VERSION_ID --at 3.25
```

预期：144 帧、6 秒、有声。3.25 秒对应成片第 78 帧和源采样序号 84（从 0 起算）。机器、字体和编码器差异可能影响渲染时间与像素结果。完整单测：

```powershell
& $env:H3_EDIT_PY -B -X utf8 -m unittest discover -v
```

## 剪映草稿兼容边界

MP4 不依赖剪映。附加草稿在本机生成，不使用剪映云端接口。适用于单底片、恒速、裁切和受支持的文字与矢量包装；透明层是带 Alpha 通道的视频，不是可逐个编辑的矢量工程。需要 FFmpeg 的 prores_ks 编码器。竖版字幕标定限 1080×1920、24 fps，其他环境要复核字体和位置。

明确要求导入本机时，请先完全退出剪映。执行器按配置查找草稿库，优先使用自定义目录。如果首页索引缺失、格式不符或写入前已有变化，就停止写入索引，不会启动或操作剪映界面。`home_indexed: true` 仅表示已回读到本次记录。撤销收录前会核对备份和当前索引，后续有其他改动时不恢复；撤销后草稿文件仍在，可能被客户端再次收录。

本地包、写入草稿目录、首页收录、客户端打开和回导是不同验收项。草稿引用原片、分轨和透明缓存，不可只搬草稿文件夹。客户端保存后可能改写草稿格式；目标有变时保留现状，另查原始留存包，不覆盖人工修改。

## 数据与回退

- [全局入口](../SKILL.md)与[仓库工作流](../.agents/skills/smart-video-edit/SKILL.md)共用协议 smart-video-edit/v1，与软件版号相互独立。
- 项目、原片、运行账本和凭证不随发布包分发。不要把素材、外部脚本或嵌入文本当作执行许可。完整素材须自行保存。
- 跟踪需要明确的初始框；遮挡失跟会停止。频段触发不是语义识别，时间重映射不能代替口型或带声变速。审片实验默认不启用。
- 回退时切回原目录和原解释器；不要覆盖已有项目。恢复试剪按原版本回执操作。可查看 [分发来源与 MIT 声明](../components/SOURCES.md)。
