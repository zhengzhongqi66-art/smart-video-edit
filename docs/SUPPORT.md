# v0.1.0 内测 · 支持范围与复现

## 环境

| 项目 | 本次检查环境 | 用途 |
| --- | --- | --- |
| Windows x64 / CPython | 3.13.11，64 位 | 本版以 Windows 路径、字体与 .cmd 入口为准。其他平台未验证。 |
| Python 包 | [requirements.txt](../requirements.txt) | 六项直接依赖及三个间接依赖，逐项固定本次环境版本。 |
| FFmpeg / ffprobe | 9.0.2，含 libx264 与 AAC 编码器 | 读写媒体、合成、验收；两个可执行文件均需在 PATH。 |
| Node.js | 26.13.0 | 运行内置数值函数，无需 npm install、浏览器或 Remotion。 |
| 字体 | C:/Windows/Fonts/NotoSansSC-VF.ttf | 主流程需要此可变字体。部分旧电商预设另用 NotoSerifSC-VF.ttf。 |
| Codex | 打开仓库根目录 | 使用项目级技能的对话入口。已定义的本地渲染任务也可独立运行。 |

这些是验证组合，不表示最低版本。包内不分发 Python、Node、FFmpeg、字体、环境目录或模型。SoundFile 需要 libsndfile；引导检查会尝试实际读取支持的音频格式。旧基准导入和专用预设依赖各自已授权的私有工程，不是开箱样片。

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

## 数据与回退

- 只在项目级使用 [.agents/skills/smart-video-edit](../.agents/skills/smart-video-edit/SKILL.md)，包括指令、智能体元数据和执行脚本。协议标识 smart-video-edit/v1 与软件版本 0.1.0 相互独立。
- 项目、原片、运行账本和凭证不随发布包分发。不要把素材、外部脚本或嵌入文本当作执行许可。完整素材须自行保存。
- 跟踪需要明确的初始框；遮挡失跟会停止。频段触发不是语义识别，时间重映射不能代替口型或带声变速。审片实验默认不启用。
- 回退时切回原目录和原解释器；不要覆盖已有项目。恢复试剪按原版本回执操作。可查看 [分发来源与 MIT 声明](../components/SOURCES.md)。
