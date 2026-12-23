# 本机数值组件与来源记录

2026-12-16 · Windows · Python 3.12.10 · Node.js 26.13.0。以下链接供人核验，运行时不读取它们。源文件由 GitHub 连接器按固定提交读取；只留下审查过的函数和完整 MIT 声明，不导入原仓库其余代码。

## 字体原件与许可

本版包含 8 款未修改的字体。Noto Sans SC、Long Cang、Ma Shan Zheng、Zhi Mang Xing、Liu Jian Mao Cao、站酷小薇体和站酷庆科黄油体取自 [Google Fonts](https://github.com/google/fonts/tree/main/ofl)，霞鹜文楷取自 [LXGW](https://github.com/lxgw/LxgwWenKai)。每款的原始来源、字体及许可的 SHA-256 在[清单](../library/fonts.json)。[字体目录](../library/fonts)按 ID 存放 TTF 和各自含版权声明的 OFL.txt。

遵循 [SIL OFL 1.1](https://openfontlicense.org/open-font-license-official-text/)。字体可用于商业视频标题和字幕。再分发字体软件时保留各自版权及许可文本，遵守保留名称条款，不得单独出售字体。软件、视频素材与媒体示例的授权不由字体许可覆盖。

### 扩展清单与分组依据

[字体清单](../library/fonts.json)逐一登记原始 TTF、版本、许可来源和两份 SHA-256。94 份文件共 88 个家族：80 个来自 [Google Fonts OFL](https://github.com/google/fonts/tree/main/ofl)，另有 [IBM Plex Sans SC](https://github.com/IBM/plex/tree/master/packages/plex-sans-sc)、[得意黑](https://github.com/atelier-anchor/smiley-sans/releases/tag/v2.0.1)、[霞鹜文楷](https://github.com/lxgw/LxgwWenKai)（Light、常规与 Medium）、[文楷 GB](https://github.com/lxgw/LxgwWenkaiGB)、[文楷屏幕版](https://github.com/lxgw/LxgwWenKai-Screen)、[小赖](https://github.com/lxgw/kose-font)、[悠哉](https://github.com/lxgw/yozai-font)、[臻楷](https://github.com/lxgw/LxgwZhenKai)。得意黑的源链接片段标记压缩包内原件名称，摘要对应 TTF 而非 ZIP。各目录 OFL.txt 是随包或同一上游的许可原文。仅上述 8 款原件随仓库提供，其余 86 份只收录元数据。依照 [SIL OFL 1.1](https://openfontlicense.org/open-font-license-official-text/) 和[使用说明 §1.1](https://openfontlicense.org/ofl-faq/) 可用于商业视频文字设计；如分发字体软件须另遵守保留版权、许可等条件，不能单独出售字体。

本机 2026-12-23 取得 [Google Fonts 公开目录](https://fonts.google.com/metadata/fonts) 快照，1,961 个家族，SHA-256 为 `89008d89fc78fda73e76d872ca0db215bdeab2e1a8c0539d1918ce4bf9c29acd`。用 [positions](font_ranking.py) 在全部家族中按 subsets 和 category 交叉分组，名次 = 1 + 本组 popularity 值更小的家族数，并列不打散；total 为全组数量，包括非 OFL 或未收录者。该位置是依[公开热度排序](https://developers.google.com/fonts/docs/developer_api#sorting)口径的本地重算，不是官方视频榜、下载总量或趋势排名。清单每个家族只展示一个主分组，未收录在目录的 8 个补充家族不参与。原目录快照留本地用于复核，不在运行时联网。详见[使用说明](../docs/LIBRARY.md#项目字体库)。

## Video Shotcraft

2026-12-17 · [Gallery](https://vincentwei1021.github.io/video-shotcraft/) / [目录索引](https://vincentwei1021.github.io/video-shotcraft/api/library.json)（目录版本 `bdd94be16d60fa8f`）/ [项目及许可](https://github.com/Vincentwei1021/video-shotcraft/blob/main/LICENSE)。为便于检索，仅用类别、卡名、效果 ID 对照 10 类、124 个卡名、150 个效果。27 与 28 共用 light-play-moves。中文标签、参数、时序、程序图形和逐帧绘制为本地实现；不包含上游 TSX、媒体、预览或运行时，不依赖 Remotion、Recordly 或在线服务。

[本地镜头表](../docs/LIBRARY.md#镜头库索引)是按表达目的做的低成本版本，不保证原卡的全部层次与节拍。04 用渐变扫色，12 用二维缩放和取景位置模拟升起，15 量化的是卡片运动而非素材帧率，17 连闪分级推近而不暂停原片；真正的定格续播用 16。35 演示刻度仅为示意，40 不代表实测数据。

第二卷 41–111 对照 71 个效果，包含 cursor-flyover。按目录中的 10 个用途归类，开发批次与演示播放顺序不参与分类。程序海报、山景、图符和模拟面板均本地绘制；透视用现有 OpenCV 平面映射，遮罩、粒子、轨迹和字形用现有 Pillow、NumPy 及代码动画组件。没有加入浏览器、在线素材或新依赖。具体替代区别参见[用途边界](../docs/LIBRARY.md#用途边界)。

第三卷 112–150 对照余下 39 个效果。绘制器复用本机 `stage` 和画布，`spatial.py` 提供平面透视、投影映射、轮廓、光点及原创月海与沙丘演示画面。墨渗使用多尺度确定性噪声，字形粒子使用本机字形掩码采样。三卷均为独立表达，不宣称与原卡逐帧等同；未加入原版模板、外部模型、网络渲染、Remotion 或 Recordly。

## manuvegax/motionsmith

- [固定提交中的源文件](https://github.com/manuvegax/motionsmith/blob/831b461b2cd0c083a0c421d4a2b98f713857114d/scripts/kit/motion-math.js)，Git blob SHA-1：`7165e1e25ce83f737f00500477c57bcc2313cc88`。
- [MIT 原文](https://github.com/manuvegax/motionsmith/blob/831b461b2cd0c083a0c421d4a2b98f713857114d/LICENSE) → [本地原样保留](MIT-motionsmith.txt)。随组件复制或分发时必须一并保留。
- 取 motion-math.js 第 13、16 行的 clamp 和 smootherstep；另取 [第 53、56–82、87–90 行](https://github.com/manuvegax/motionsmith/blob/831b461b2cd0c083a0c421d4a2b98f713857114d/scripts/kit/motion-math.js#L53-L90) 的 steps、cubicBezier、aeEase。再次核对原文件 Git blob 和 LICENSE blob，按原行直接提取，不执行上游脚本。三个新增函数按 LF 拼接（末尾无换行）的 SHA-256 为 `a945cdfda93175086fdeaac3f91a25de6a358cc5f35db284580ea6bed98b607e`。
- 动效库通过 numeric.cjs 和 bridge.easing 一次生成整条曲线。smooth 为原五次平滑；quick 用贝塞尔控制点，settle 用关键帧影响与速度，ticks 用 12 阶。曲线配置、标题版式及美术风格为本项目自有，未导入上游模板、素材或演示数据。

### 第二阶段补充 · 2026-12-17

GitHub 重新读取上面同一固定版的 motion-math.js 并核对 blob 为 `7165e1e25ce83f737f00500477c57bcc2313cc88`，继续随代码保留 [MIT 原文](MIT-motionsmith.txt)。两组纯函数按原行提取，以下 SHA-256 按 LF 拼接、不含末尾换行，由 test_scene2 校验：

- 第 10、171–181、183–186 行：TAU、spring、springFromPhysics。摘要 `644ec5e6a02e2233d910d73e7ce32d4b8333a67a7a48553e7836dd57810f6583`。
- 第 252–265、429–433、435–448 行：pathSampler、resamplePath、signedArea、alignPaths。摘要 `c5f6822354392354cd82cb3a614283df7a137110dd959c3d5c1cad55504eedbe`。

只扩展现有本机数字桥：弹簧按时间一次采样，形变按轮廓整批对齐，文字按码点数组经 Node 内置 Intl.Segmenter 返回字素长度，不启动浏览器、不执行工程表达式。逐帧几何采样和合成走 NumPy、Pillow 与 OpenCV，不引入其他动画运行时。

新增声明 [FontTools 4.61.1](https://github.com/fonttools/fonttools/tree/4.61.1)（[MIT](https://github.com/fonttools/fonttools/blob/4.61.1/LICENSE)），使用本机已安装的 svgLib.path、pens.basePen、misc.bezierTools。已核对本机发行包元数据及 licenses/LICENSE，未启用 extras，不打包库、测试字体或上游资源。若另行分发该库须保留对应声明。未依赖 svg.path、SciPy、blend_modes。导入路径和排版字体的素材许可独立于库许可。

### 第三阶段补充 · 2026-12-17

通过 GitHub 重新核对同一 [MotionSmith 固定提交](https://github.com/manuvegax/motionsmith/blob/831b461b2cd0c083a0c421d4a2b98f713857114d/scripts/kit/motion-math.js) 的 blob `7165e1e25ce83f737f00500477c57bcc2313cc88`。按原行提取第 268–272、385、388–395、422–425 行的 hash、halton、exposureTimes 和 particle。片段 LF 拼接、不含末尾换行的 SHA-256 为 `1c75a5c9b50e8f9ac98c32a3ee8a7a846ab61ad42a78af17d20d2b6927ec9fd7`，由 test_scene3 校验，沿用[随附 MIT 声明](MIT-motionsmith.txt)。

快门使用上游时间偏移与权重，不叠加亚像素抖动。按种子和生命周期批量生成粒子相位、随机参数，不按粒子逐帧启动 Node。旧 spatial.project 的单面固定中心投影与普通 alpha 辉光无法直接表达移动相机和按亮度扩散；在 [optics.py](optics.py) 复用 OpenCV Rodrigues、透视映射、Pillow 及 NumPy 扩展。未接入其他任务的 lightfield，后者不属于此引擎的必需依赖。去掉新效果及相机/平面/快门字段、移除粒子层可回到原场景组合；不能把无效果的回退算成第三阶段通过。

## deifos/Agentcut

- [固定提交中的源文件](https://github.com/deifos/Agentcut/blob/7a4a186fc65b0caa6c4c8236f8fd09ab396ac46e/packages/agentcut/template/runtime/framing.ts)，Git blob SHA-1：`3434eb25e6f11dfe804dc95c033adec73fe51526`。
- [MIT 原文](https://github.com/deifos/Agentcut/blob/7a4a186fc65b0caa6c4c8236f8fd09ab396ac46e/LICENSE) → [本地原样保留](MIT-agentcut.txt)。随组件复制或分发时必须一并保留。
- 取 framing.ts 的 framingCropAt；移除类型导入、导出标记和签名中的 TypeScript 类型，保留函数体。仅计算矩形，不执行网页或视频渲染。

## WhiteTowerAI/cut-as-code

- [固定提交中的源文件](https://github.com/WhiteTowerAI/cut-as-code/blob/a96c13e6eaa72e6882e78df08ee4c04fa7be3bc4/skills/video-understand/scripts/projectlib.py)，Git blob SHA-1：`7cbbf5bbd9169a04350ba83fab73f56c17114591`。
- [MIT 原文](https://github.com/WhiteTowerAI/cut-as-code/blob/a96c13e6eaa72e6882e78df08ee4c04fa7be3bc4/LICENSE) → [本地原样保留](MIT-cut-as-code.txt)。随组件复制或分发时必须一并保留。
- 取 projectlib.py 第 1816–1817、2062–2083 行的 _rounded_time、source_to_program、program_to_source 原函数。外围将四元组转换为数值区间，终点用十进制计算。

## 使用与限制

- 从 项目根目录导入 `components.bridge`。源秒与成片秒双向换算均以单源、左闭右开、六位小数为准；保留区间外返回 None。重复使用同一段源片时应按镜头 ID 拆开传，否则上游只取第一个匹配区间。变速必须大于零。
- `easing(n, curve="smooth")` 至少两帧，首尾为 0 和 1。`crop_boxes(keys, times)` 的关键帧按源秒递增，坐标为像素 x/y/宽/高；区间外延用最近端点，硬切分组调用。上游不限制画布边界，最终裁切和取整由画面层负责。
- 依赖 Python 标准库和本机 Node.js；每批只调用一次 Node，stdin/stdout 交换数字 JSON。绝对脚本路径，不继承 NODE_OPTIONS，不调用 npm、服务、模型、下载或第三方包。Node 缺失或出错时显式失败，不替换算法。时间函数不需要 Node。
- 回退：由调用方改用已确认的显式入出点、基础缓动或固定框并标明降级；不把回退结果记为联调成功。全部文件仅在本目录，不改变原工程。

## 独立验证

在 项目根目录运行 `python -B -m unittest components.test_bridge -v`，8 项覆盖缓动曲线和摘录一致性、映射反算、删段与变速边界、420 帧单批缓动、裁切边界、25 fps 变速 + 聚焦、错误输入及 Node 缺失、三份许可证 Git blob 完整性。源秒 12.4 在 30 fps 下由成片帧 372 调整至 360，删去对应源区间返回 None。独立函数验证不等于成片效果、系统级断网或全部交付依赖的许可验收。

- bridge.py SHA-256：`1cc8ac268f8c69e0a8506d0accbdf93bb0833f45b72678b2055839ee48115333`
- numeric.cjs 第二阶段 SHA-256（LF）：`f0797af2220e6b1591ea6a67860c5ab2e1e738b0acd819812d352119053bd80d`
- numeric.cjs 第三阶段 SHA-256（LF）：`3943f7fa2816eab8310dd022ce5c014873998a831f3efbc0cc4dd668adbf4996`
