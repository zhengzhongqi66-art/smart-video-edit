# 批处理、风格和动效

目标：第一次把判断固化成规则或模板。第二批只换素材。常规执行不需要对话、私有模型、账户、联网推理或按片生成脚本。用户仍只需要对 Codex 说话；下面是维护者用的本机接口。

## flow：通用动效与跟奏

调色独立于动效。只要暖调暗角走 `flow tone`（printtone 层，vignette 0–0.8），不用创建谱带；明确允许改底片时才给 classical 加 --warm。标题可按需加 --composer、--subtitle；主标、上标和副标分别以 headline、composer、subtitle 定位。封装层沿用动画引擎按段缓存，改动外观仍需重绘所在段，不等于零渲染。

先查 `director.cmd flow`。按交付物选最小入口，不按“钢琴”“音乐”“粒子”单个词触发组合。原项目改字或移动先按确切版本 locate / change；不要重建。只随音量变化走 skill drive；普通粒子发射走 scene；光源、折射走 lightfield。以下是 Codex 内部操作，用户不用填表。

- 通用层：gather（聚字，text、font）、trail（路径揭示，width）。可直接放在商品、教学、MV 等已允许包装的图层框，遵守保护和素材规则；独立建档只覆盖单片 intro / tutorial。flowfx 的 axis、envelope、shape_dust 可单独处理曲率、边缘渐隐和任意灰度轮廓收拢，不读取 MIDI。自定义动效不等于物体识别。
- 分析：`flow align --video 源片 --approved-sources --start 源秒 --seconds 长度 --midi 已核准谱.mid --track 轨号`。可选 mido，仅此路径需要，不自动安装。使用原序，或按已核实的演奏次序重复指定 `--span 起拍 止拍`（左闭右开，可跳过或重播）。只对完整所选谱段做动态时间规整；非自动识曲或自动判反复。分析范围 ≤299 秒。平台差异、错音、反复不一致需人工复核；similarity 不是准确率。可换成 `--calibrated 本地表` 导入已核准的 beat,source_sec,midi 三列，注释以 # 开头。返回 sync，不试剪。
- 建档：`flow title|trail|score|classical --video 源片 --approved-sources --project 新ID --start 源秒 --frames 帧数 --fps 24`。title、classical 先做字样检查，再加 --title / --font。score、classical 必须提供 --sync 和 --reviewed-sync，只在确实核对后使用。核对授权包括原声、谱源和实际用途。只加谱带不加片名选 score。组合模板不是历史成片像素复刻，呈现单行旋律而非双手印刷谱；不自动改色调或声音。
- 外观：--ink / --halo 为 RGB 颜色，--dust 为粒子强度 0–1，--bend 为相对框高的有符号振幅（±0.2 内）。跟奏粒子仅在右侧聚集，左侧只淡出。另可在项目层调 softness。缓存键不含这些外观值；换轨或反复顺序复用音频特征，换视频或分析范围重新计算。无须再次读取乐谱即可重画已建项目。改动原声、源入点或段时钟须重新绑定。
- 仅在授权试剪后走 render → delivery verify → report --version；clean 移除包装。批量、教学验收和电商物料审批仍按原工作流，flow 不绕过专用流程。

## 项目字体库

**多维标签不是白名单。** [字体标签](library/font-facets.json)记录笔形、气质、适用场景与可搭配笔形。再结合清单里的建议角色、真实字重及描述。它们可以重叠：一款字体既可做重音，也可在另一幅画面中缩小用于落款。按实际文案使用 `fonts --text "春风又至" --prefer 手写,温厚 --prefer 回应 --role lyric --pair-with zhimangxing --size 48 --json`。默认 echo 寻找笔形呼应；contrast 更看重互补和区分。主字与副字可分别查不同文案。

- --prefer、--pair-with 和 --role 只调整顺序，不删候选；多个词分别计分，不要求全部命中。看 affinity.matched、unmatched、pair 对比理由；偏好分不是审美结论或人气排名。没有标签的新字体仍可按真实条件出现在结果里。明确要求严格按原角色才加 --strict-role。--script、--category、--face、--top 仍为显式限制，默认不加。
- 带偏好查询会返回 sample：按选定字号、字重抽样测字面高度、墨量与笔画宽度，不能代替逐字覆盖和实际画面复核。细腻的气质与 ≤300 的物理字重是两件事；选定搭配后必须核对实际版面。查询只给出候选，不自动修改工程或替换已核准的字体。

> “用‘落日归舟’对比两种中文标题，再试试窄边直排。先看字样，不出片。”

**先看字，再定位置。** 下载仓库即可用 8 款字体。清单共登记 94 份原件（88 个家族），其中 86 份标为 `optional`，只记录来源和校验信息，不随仓库分发。下表从 `notoserifsc` 起是扩展示例。未配置的扩展不参与自动选字；点名指定时若缺文件、缺字或摘要不符，会给出原因，不会换成别的字体。

需要扩展时，按[字体清单](../library/fonts.json)的来源准备对应版本，将原始 TTF（按 `file` 命名）与该版本的 `OFL.txt` 一起放入 `library/fonts/字体ID/`。不必安装到系统，不要混用不同版本。可让 Codex 用实际文案核对原件、许可和可用字重。上游原件变更时不要直接改摘要来绕过校验。

字体是多片型共享的文字资产，不按某部参考片固定搭配。先定文字任务、阅读时长和避让框，再筛实际文案、字重与字号，最后看构图。角色是编辑建议，语种是来源分组，都不能代替逐字覆盖检查。选字不代表准许加字，不为净版加字。

- 中文细字先用 `director.cmd fonts --script zh --thin --size 46 --text "风过青山" --specimen --json`。--thin 仅取原件支持 300 或更细的字重，优先 200；确切粗细改用 --weight 300。两者互斥。默认对照 400 或原件最接近的可用字重。可重复 --face 点名。原件缺失、摘要不符、缺字或字重不支持会列入 excluded，不代换。
- --script 可用 sc、tc、hk、zh（前三者合并）、jp、latin。--role 分 title、lyric、caption、body、credit、number；--category 分 sans、serif、handwriting、display、mono。比如教学步骤先查 caption/body；电商价量看 number；片名看 title，长句看 lyric 或 caption。细字在复杂画面及小画幅中要另外看压缩结果，不靠减小不透明度或人工描粗模拟字重。
- --box 宽 高 检查原字号单行（含基础文字层的边距）或直排单列，不悄悄缩小。--vertical --tracking 12 可对照直排。--specimen 按页出明暗底样张，横排过长的缩略会标明；不加则只读。--json 返回可用项的 settings、测量框、排除原因和样张路径。选中后复制 settings 到实际图层；水平样字还需决定 kind、动效、分行及所在框。chapter 和 gather 另按组件框复核。无合适项就报告缺项。
- --top N 只取各组前 N 名，不把筛掉的补成新名次。按 [Google Fonts 目录](https://fonts.google.com/metadata/fonts) 的语种子集和原 category，用 popularity 由小到大在**全组**计算，保留并列、分母和原值；[来源记录](../components/SOURCES.md#字体原件与许可)。无同口径名次的补充款默认可查，不参与 --top。不同组不能直接比，尤其留意只有一家入组的情形。不是行业市占率或审美排名。

普通 reveal、type、metric、chapter、end 及 gather、column 按清单 ID 指定 font。可变字体按原件轴序调整 wght，其余轴保持默认；固定字重按原貌，不合成粗体。chapter 编号保留模板字，reveal 可叠加 scene 逐字效果。普通层省略 font 时仍优先用系统 Noto Sans SC。motif、预制镜头与已转轮廓的 SVG 不能直接换字。SRT 仅承载文本和时码。flow title / classical 可配 --font 与 --weight。新导出按准确版号报告 position.typography，不由现有字体库反推老成片。

**直排文字**：column 为单列正立字，需 font、box、text；size 默认 48 px、tracking 为额外字距。普通空格增加一个字号的停顿，可选 offsets 按非空格字符给出横向像素偏移。整列居中，不自动改字号；错位后也必须落在可用框内。rise、fall 为整组淡入淡出帧数，至少留一帧完全显示。浅深底切换时只在有依据的帧用 color_keys，列不重排；不自动猜切点、读歌词、变更原声或切底片。多列用独立命名层，不用于连写文字或必须旋转标点的专业竖排。示例为已许可图层，非默认处方：

```json
{"kind":"column","name":"aside","font":"notosanssc","weight":300,"text":"落日 归舟","size":42,"tracking":10,"offsets":[0,0,12,12],"box":[112,300,100,420],"at":[24,96],"color":"#F6F2E7","color_keys":[[36,"#182C30"]],"rise":8,"fall":8}
```

以上从段内第 24 帧开始，在层内第 36 帧（段内第 60 帧）换色。protect、layer_policy 和 avoid 仍生效，不能借直排解锁。以下仅列常用项，全部款式和出处见[字体清单](../library/fonts.json)。

| ID | 名称 | 适用 |
|---|---|---|
| notosanssc | Noto Sans SC | 通用黑体、可变字重 |
| longcang | 龙藏体 | 校园、手记 |
| zhimangxing | 志莽行书 | 写意歌名 |
| mashanzheng | 马善政楷书 | 毛笔标题 |
| zcoolxiaowei | 站酷小薇体 | 电影字幕 |
| zcoolqingkehuangyou | 站酷庆科黄油体 | 综艺标题 |
| liujianmaocao | 刘建毛草 | 短题字，须确认可辨认 |
| wenkai | 霞鹜文楷 | 长句、正文 |
| notoserifsc | Noto Serif SC | 宋体，200–900 |
| wenkai-light / yozai | 霞鹜文楷 Light / 悠哉 Light | 细笔手记，300 |
| ibmplexsanssc | IBM Plex Sans SC Light | 小标题、署名，300 |
| chirongoroundtc | 昭源环方 | 圆体，200–900 |
| inter / fraunces | Inter / Fraunces | 西文无衬线 / 衬线，100–900 |
| robotomono | Roboto Mono | 等宽计时，100–700 |

原件存放在本机 library/fonts/字体ID/ 下，与 OFL.txt 成对保留；[清单](../library/fonts.json)记录原始网址、版本和两份 SHA-256。工作区迁移须单独备份该目录，不能只复制代码。只接受已登记的字体 ID，缺字、缺文件或摘要不符时报错，不悄悄换字体。更换版本时先核实许可并用新 ID 登记，保留历史版原件。撤销指定字体时移除图层 font 并重新检查断行与遮挡。

## 按画面留白排字

> “演示段第 0.5 到 2.5 秒显示‘打开设置’，下面配一行 SYNC。左边的操作区不要挡。”

先看画面，再排字。`responsive` 在允许的时间窗内采样，比较不同位置的亮度、纹理、运动变化和画面重心。把主标题、副文案分层，结合实际字形和阅读时长选择位置、字重、字号与入场时间。避让区要由创作者或 Codex 明确标出，程序不会自动识别人脸和按钮。

- **选用方式**：想在已有标题框里选动效，用 `adaptive`。要根据画面找留白，用 `responsive`。原片上新增文字须点明段落和允许叠加的范围。只要净版，不增加文字层。
- **空间或时间不足**：不截字、不加长素材。若所有候选都遮挡操作、对比不足或读不完，保留原画，返回原因。已有手动布局、字幕或操作锁的段不强行覆盖。
- **复查与修改**：规划时看 `staging` 中的选用理由、落位框和阅读帧数。试剪前核对 `layout_key`，决策变化要重排；成片按指定版号查 `position.typography`，可见当时生效的字体、字重、时间范围和摘要。旧版未记录的字段不事后猜测。

下面是上例对应的单项目规划入口。`demo` 必须是实际存在的段 ID，时间按段内秒计，避让框按画布像素的左、上、宽、高填写。不会直接渲染。

```powershell
.\director.cmd skill plan "素材目录" --type intro --staging responsive --typeset demo auto 0.5 2.5 full "打开设置" SYNC --avoid-box demo:0,0,750,1080
```

`--typeset` 后依次是段 ID、用途、开始秒、结束秒、排字范围、主文案、副文案。用途可选 `auto`、`title`、`lyric`、`credit`、`instruction`、`metric`、`caption`；范围用 `full` 或像素框，无副文案用 `-`。同段不混用指定效果和原样保留。参考[画面采样](../components/picture_field.py)、[排字决策](../components/responsive.py)和[分段保护](../components/layer_policy.py)。

## 场景动画

按需在某段添加 `scene`，不改素材入出点、不改声音、无需新插件。原来的 `layers` 仍决定画面顺序；未选中的层按原样绘制。不在明确原样、已锁或受指定叠加范围约束的段上套用新场景。引擎在 [scene.py](../components/scene.py) 与 [scene_paint.py](../components/scene_paint.py)，[联动标题](../components/scene_preset.py) 是可替换的模板，并非另一条视频制作流程。

内部接口：`director.cmd skill scene` 查属性、曲线和效果。加 `--project 新ID` 建立 6 秒 24 fps 静音联动标题，可带 `--portrait`、`--title`、`--subtitle`。只生成本机图形与可复剪计划，随后仍走标准 plan / render / delivery verify。按具体版本和秒数查 report 或 skill locate，`scene_at` 按该版快照重算段内参数、各层世界矩阵、局部透明度和效果值，不是像素检测。净版不带场景；纯图形段应当提供干净底片。

下面的片段可加在已有 60 帧段内的 `scene` 字段中；示例中相邻的两层分别叫 `hero`、`label`，名称在段内唯一。

```json
{
  "controls": {"hit": [[0,0,"quick"], [12,1,"smooth"], [31,0]]},
  "groups": {"product": {"pivot":[960,540], "scale":{"bind":"hit","mul":0.1,"add":1}}},
  "nodes": {
    "hero": {"parent":"product","rotate":[[0,-8,"settle"],[30,0]]},
    "label": {"parent":"product","y":{"bind":"hit","mul":-40},
              "effects":[{"kind":"tint","amount":{"bind":"hit"}},
                         {"kind":"glow","radius":12,"amount":{"bind":"hit","mul":2}}]}
  }
}
```

- 关键帧统一使用段内帧，非素材秒或层内帧。层的 `at` 仍为左闭右开。数值、递增的 `[帧,值,到下一点的曲线]` 列表或 `控制值 × mul + add` 三选一。首尾外保持端点；默认 linear，另有 hold、smooth、quick、settle、ticks。控制轨只用数值或关键帧，不解释任意代码。
- `pivot` 是画布像素坐标，默认层框中心或组的画布中心。先缩放（scale 乘 sx/sy），再顺时针旋转（rotate，度），最后平移（x/y，像素），父变换作用在子变换之后。每组成员连续，最多八级。先做子层再做组效果，同一组只合成一次组透明度。
- 每层或组按顺序最多八个效果：blur、tint、glow、shadow。半径和阴影偏移用屏幕像素，颜色用 #RRGGBB 或 accent。当前先裁到画布再处理效果，不模拟画外光源。避让使用原版布局预检和逐帧变换后的保守包围框，包含效果扩边。
- 支持普通媒体、seam、基础文字、panel、focus、orbit、ruler；旧 enter/exit 改用 x/y。暂不包裹 shot、motif、场内光效或整屏转场，不把镜头兼容测试说成全库已迁移。非基础模式使用现有 MotionSmith 缓动和本机 OpenCV、Pillow、NumPy。场景不允许 basic 降级改轨迹。

### 第二阶段动画组件

查询能力仍用 `director.cmd skill scene`。可用 `--project 新ID --preset orbit` 建 7 秒、24 fps 的无声演示，支持改标题、副标与竖屏。原有 signal 模板仍是默认。模板只组装数据和生成独立图形，画面走统一执行器。见 [orbit 示例](../components/orbit_preset.py) 与 [组件来源](../components/SOURCES.md)。

| 入口 | 语义与边界 |
|---|---|
| controls → 名称 → spring | 质量 mass、刚度 stiffness、阻尼 damping、起始帧 start、初末值 from/to。按真实秒数整批采样，保留过冲；绑定 opacity 等有限范围值时预检所有采样，不静默截断。不是刚体碰撞系统。 |
| 节点 / 组 follow | d 为单段连续 SVG 路径，坐标在父空间内；progress 按累计弧长取 0–1，orient 自动沿切线旋转。pivot 对齐路径点，x/y/rotate 仍可附加偏移。没有分析实拍运动。 |
| reveal 节点 letters | progress 驱动逐字入场，order 取 forward、reverse、center，stagger 为错峰比例，lift、scale、turn 为起始偏移、缩放、角度。按字素分段、沿用现有行宽字号；优先于旧 rise，超框部分按层裁切。 |
| 节点 / 组 mask | kind 为 rect 或 ellipse，x/y 为画布左上角，w/h 为尺寸，feather 羽化、invert 反向。效果和组内合成后再裁，跟随需求需同步绑定坐标。零面积隐藏，反向则全显。不做主体识别或自动抠图。 |
| vector 图层 | box 中等比适配 viewBox，d 支持直线、二次/三次曲线和椭圆弧；fill 奇偶填充、stroke 描边、width 线宽。节点 draw 控制描边进度，不影响填色。morph 用目标 d 与 progress 在同一 viewBox 中做等数量闭合轮廓变形，按子路径顺序配对，最多 16 对。不自动匹配洞与外轮廓。 |
| 节点 / 组 blend | normal、screen 滤色、multiply 正片叠底、soft_light 柔光、overlay 叠加、dodge 颜色减淡。按层序在所属组内混合；要与底片混合，应给组本身设置 blend。 |

同一条轨迹同时用作描边与跟随时，令两者绑定同一进度，图层的 viewBox、box 与跟随父坐标对齐。局部图标可用 `components.vector.from_svg(本地片段, 名称前缀, box)` 转为工程路径层；仅接受带 viewBox 的独立 svg/path、纯色、无脚本、无外链、无 CSS 或嵌套变换的子集。按本次授权使用和保存路径数据，不把客户图标放入模板库。效果、遮罩及路径状态可按版号、秒数在 scene_at 中检查。

### 第三阶段动画组件

`director.cmd skill scene --project 新ID --preset amber` 仅创建 6.5 秒、24 fps 的本机示范，可改标题、副标和横竖屏。虚构香水与棚景由[示范模板](../components/amber_preset.py)绘制，不用客户素材。原片上只加效果时保留 media 底层，在获准区域的装饰层使用以下字段。按原有 render → delivery verify → 带版本 report / skill locate 交付。回执 scene_at 含相机、图层矩阵、景深效果、快门偏移与粒子参数。

| 控制 | 使用方法和限制 |
|---|---|
| scene.camera | x/y 平移、z 向前、roll 顺时针相机转动（度）、focal 像素焦距、focus 世界焦平面 z、aperture 虚化强度（0 关闭）。都可使用关键帧或共享绑定。没配置 plane 的标题等仍为屏幕层。 |
| 节点 plane | 对独立层设置 z（正值为远）、yaw、pitch。先继承父组平面变换，再以变换后的 pivot 倾斜，最后经针孔相机投影。回执是 3×3 齐次矩阵，映射后需除以第三坐标。按原层序遮挡，不自动按 z 重新排序。层深度一致时共用 pivot 才能拼成一件物体。 |
| 景深 | 按层心深度近似离焦：半径为 aperture × abs(z − focus) / (focal + z − 相机 z)，上限 36 px。先做节点效果再做景深，焦内基本清晰。不是三维建模、像素深度估计或真实镜头光圈值。焦点转移须由创作计划指定。 |
| 节点 shutter | angle 0–360 度，samples 2–12，默认 180 度、5 次。仅显式开启时采样节点、祖先和相机的几何变换；段内边界截到图层首末帧，预乘透明通道后按权重合成。锁定当帧素材，文字内容、图形内部运动、粒子自身和底片内部动作不作时间插帧。 |
| effects | light 是屏幕坐标椭圆光池，x/y 中心、width/height 扩散尺度、angle 方向；不改变透明度。bloom 按 threshold 亮度提取可见高光，radius 控制双尺度扩散。两者均可调 amount 和 color。原 glow 仍按透明轮廓发光。 |
| particles 层 | emitter.mode 可选 dust 漂浮、jet 持续喷流、burst 单次爆发。count 1–1600、seed 固定随机种子、life 秒、size 像素、speed 像素/秒、gravity 像素/秒²、angle 方向与 spread 角宽（度）、origin 层内比例、color 实色。按局部秒采样，可与遮罩、投影、混合模式及发光组合。 |

示例：`"camera":{"focus":[[0,500,"smooth"],[36,0]],"aperture":40}` 使焦点从远景移向主体；给背景节点加 `"plane":{"z":500}`，主体节点加 `"plane":{"z":0,"yaw":[[0,-20],[48,0]]}`。只有快速移动的包装层才加 `"shutter":{"angle":180,"samples":6}`。先用局部预览衡量渲染时间和可读性，再决定是否保留。

### 第四阶段素材驱动

入口 `director.cmd skill drive`，只在明确获准后由 Codex 执行。下例为建档，不会覆盖项目或触发渲染；项目名须换为未使用的 ID。正式使用同一条 render → delivery verify → report / skill locate 链路。

| 需要 | 建档参数示例（接在入口之后） |
|---|---|
| 自测 | `demo --project probe`：新生成 6 秒旋转唱片和节奏声。跟踪器只读编码后的视频，不读取生成轨迹。 |
| 原声驱动 | `clip --project take --video 本机片.mp4 --frames 120 --fps 24 --react`。原声继续整轨播放，不重新编曲。 |
| 跟踪、独立音乐和变速组合 | `clip --project sync --video 无声底片.mp4 --frames 120 --roi 80 90 160 160 --music 配乐.wav --ramp 0:0,36:60,60:72,72:72,119:119`。三项可独立选取。 |
| 横条 / 折线 | `chart --project series --title 各段耗时 --csv 实测.csv --unit 秒 --note 本机采样 --style line --digits 2`。默认 bars，可选 --portrait。UTF-8 表头 label,value，2–6 个唯一短标签、非负有限数，等间距类别，不推断缺失值。 |
| 版本对比 | `chart --project cost --title 渲染耗时 --compare 原工程 早版号 晚版号`。核对指定工程快照、回执、帧范围、模式及全量重绘标记，取单次 elapsed_s，不外推平均性能。 |

**复用方式。** [drivers.bake](../components/drivers.py) 把控制轨写进已有 scene，在受支持的段中传入绑定过的 assets、原整轨、段起始帧 offset 及可选 roi、sound。按 scene 属性绑定复用，不要求使用示例样式。跟踪输入限定第一层等比完整视频，框为入点源像素 x/y/宽/高。OpenCV 双向金字塔光流过滤误配，RANSAC 拟合位移与尺度，输出画布偏移 dx、dy 和倍率 extent。纹理、有效点或匹配不足时停止，不自动重识别。需人审漂移和遮挡。

声音按成片时间读 48 kHz 双声道，按帧做 RMS、Hann 窗 FFT 和瞬态检测；level、bass、mid、air 是段内分别归一化的相对量，onset 是节奏候选，不是 BPM、歌词或语义识别。跟踪按重映射后的画面取样，声音按原整轨前进。控制轨、来源指纹与时钟进快照；修改这些输入须重提取。普通重绘和按秒查回执不重复跑分析。

**时间与数据。** media.time_map 用 [输出局部帧, 入点后的源采样序号, 可选 linear/smooth]，从双零覆盖到末帧。以输出 fps 采样，不是 VFR 文件包号；只向前跳帧或重复，不倒放、不生成中间帧。限 4096 输出帧、24/25/30 fps，不叠加 speed、源路径、锚点、保护段、分轨或变速带声底片。净版移除包装，保留剪辑时钟与整轨。回执 position.sources 的 grid_frame 与 source_s 可对回源片。chart 冻结行、出处及指纹；charts_at 中 value 是原始数，reveal 是图形进度，display 是揭示完成后的数字。更新 CSV 不追改旧版。

## 镜头库索引

[看 10 类镜头的取样图](GALLERY.md)

按镜头用途分类，三卷合并检索。开发成本只用于排期，不作为分类、风格或推荐依据。已实现 150 个效果，对应 124 个配方卡名。效果 ID 与原始分类来自目录对照，中文名称、时序和绘制为本地实现。[设计来源与简化范围](../components/SOURCES.md#video-shotcraft)

样片时间为 30 fps 默认演示合辑内的分:秒。卷 1 为 01–40（01:31.6）；卷 2 为 41–111（02:54.4）；卷 3 为 112–150（02:03.2）。单组预览或改时长后应按对应版本的回执定位。17、21、26、50、64、145 等有快速切换或闪动。

[开场与品牌 · 11](#开场与品牌) | [摄影机运动 · 13](#摄影机运动) | [转场 · 19](#转场) | [动态字体 · 25](#动态字体) | [UI 入场 · 22](#ui-入场) | [交互演示 · 13](#交互演示) | [数据可视化 · 9](#数据可视化) | [光效与强调 · 23](#光效与强调) | [节奏设计 · 8](#节奏设计) | [片尾 · 7](#片尾)

### 开场与品牌

| 编号 | 镜头 | 卷 / 起点 | 秒 | 正式输入 | 效果 ID | 配方卡 |
| --- | --- | --- | ---: | --- | --- | --- |
| 12 | 拉升揭示 | 1 / 00:26.4 | 2.4 | 画面 | `crane-rise-reveal` | `crane-rise-reveal` |
| 53 | 字中有景 | 2 / 00:28.4 | 2.2 | 画面、标题 | `text-as-mask` | `text-as-mask` |
| 57 | 墨印开场 | 2 / 00:37.0 | 2.4 | 标题、1 项文案 | `brand-ink-open` | `brand-ink-open` |
| 59 | 字标结晶 | 2 / 00:41.6 | 2.6 | 标题 | `letterspace-materialize` | `letterspace-materialize` |
| 83 | 图符染色 | 2 / 01:38.0 | 2.2 | 程序生成 | `icon-field-colorize` | `icon-field-colorize` |
| 112 | 流光地貌 | 3 / 00:00.0 | 3.4 | 标题 | `dataviz-landscape-open` | `dataviz-landscape-open` |
| 113 | 碎片拼境 | 3 / 00:03.4 | 3.0 | 画面 | `fracture` | `fracture` |
| 114 | 星芒飞牌 | 3 / 00:06.4 | 2.6 | 画面 | `magician-card-flourish` | `magician-card-flourish` |
| 115 | 椭圆星环 | 3 / 00:09.0 | 3.4 | 两份画面、标题 | `orbit-ring-title-open` | `orbit-ring-title-open` |
| 116 | 剧场追光 | 3 / 00:12.4 | 3.2 | 画面、标题 | `spotlight-hero-card` | `spotlight-hero-card` |
| 117 | 断笔显字 | 3 / 00:15.6 | 2.6 | 标题 | `stroke-segment-build` | `stroke-segment-build` |

### 摄影机运动

| 编号 | 镜头 | 卷 / 起点 | 秒 | 正式输入 | 效果 ID | 配方卡 |
| --- | --- | --- | ---: | --- | --- | --- |
| 13 | 急推回弹 | 1 / 00:28.8 | 1.8 | 画面 | `crash-zoom-punch` | `crash-zoom-punch` |
| 41 | 山海视差 | 2 / 00:00.0 | 2.8 | 画面 | `multiplane` | `depth-layer-moves` |
| 46 | 俯仰起屏 | 2 / 00:11.8 | 2.0 | 画面 | `tilt-reveal` | `overhead-camera-moves` |
| 47 | 后拉孤岛 | 2 / 00:13.8 | 2.4 | 画面 | `pull-back-isolation` | `tension-camera-moves` |
| 111 | 光标飞越 | 2 / 02:50.4 | 4.0 | 画面 | `cursor-flyover` | `cursor-flyover` |
| 120 | 空间巡展 | 3 / 00:25.2 | 4.0 | 两份画面 | `basic-3d-scene` | `basic-3d-scene` |
| 121 | 贴面巡航 | 3 / 00:29.2 | 3.0 | 画面 | `graze-face-tour` | `graze-face-tour` |
| 122 | 桌面俯降 | 3 / 00:32.2 | 3.0 | 两份画面 | `overhead-tabletop-drop` | `overhead-camera-moves` |
| 123 | 爆炸分层 | 3 / 00:35.2 | 3.4 | 画面 | `exploded-view` | `space-camera-moves` |
| 124 | 高空俯冲 | 3 / 00:38.6 | 2.6 | 两份画面 | `drone-dive-landing` | `space-camera-moves` |
| 125 | 侧立滑行 | 3 / 00:41.2 | 2.8 | 画面 | `steep-tilt-glide` | `steep-tilt-glide` |
| 126 | 凝时环绕 | 3 / 00:44.0 | 3.4 | 程序生成 | `bullet-time-freeze-orbit` | `tension-camera-moves` |
| 127 | 终端穿梭 | 3 / 00:47.4 | 4.2 | 6 项文案 | `terminal-3d` | `terminal-3d` |

### 转场

| 编号 | 镜头 | 卷 / 起点 | 秒 | 正式输入 | 效果 ID | 配方卡 |
| --- | --- | --- | ---: | --- | --- | --- |
| 18 | 整屏上推 | 1 / 00:39.4 | 1.8 | 两份画面 | `bottom-push-stack-wipe` | `bottom-push-stack-wipe` |
| 19 | 圆心光圈 | 1 / 00:41.2 | 2.0 | 两份画面 | `circle-match-iris` | `circle-match-iris` |
| 20 | 对开门 | 1 / 00:43.2 | 1.8 | 两份画面 | `barn-door-split` | `page-turn-transitions` |
| 21 | 闪白切换 | 1 / 00:45.0 | 1.6 | 两份画面 | `flash-cut` | `shot-transitions` |
| 44 | 双面翻牌 | 2 / 00:07.4 | 2.0 | 两份画面 | `card-flip-reveal` | `card-flip-reveal` |
| 61 | 接力引线 | 2 / 00:46.4 | 2.8 | 两份画面 | `line-carry-transition` | `line-carry-transition` |
| 62 | 横甩换景 | 2 / 00:49.2 | 2.4 | 两份画面 | `whip-pan` | `shot-transitions` |
| 63 | 窗口接管 | 2 / 00:51.6 | 2.2 | 两份画面 | `mask-wipe` | `shot-transitions` |
| 64 | 信号撕裂 | 2 / 00:53.8 | 2.0 | 两份画面 | `glitch-displace` | `tear-streak-transitions` |
| 66 | 遮挡偷切 | 2 / 00:58.2 | 2.0 | 两份画面 | `invisible-cut` | `transition-hidden-cut` |
| 67 | 斜面对撞 | 2 / 01:00.2 | 2.4 | 两份画面、标题 | `versus-slam` | `transition-hidden-cut` |
| 68 | 琥珀漏光 | 2 / 01:02.6 | 2.2 | 两份画面 | `light-leak-burn` | `transition-hidden-cut` |
| 69 | 穿字入景 | 2 / 01:04.8 | 2.6 | 两份画面、标题 | `letterform-zoom` | `transition-travel` |
| 70 | 三态渐变 | 2 / 01:07.4 | 2.2 | 程序生成 | `gradient-transition` | `gradient-transition` |
| 142 | 翻飞聚散 | 3 / 01:35.0 | 3.0 | 两份画面 | `card-flock-tumble` | `card-flock-tumble` |
| 143 | 拼贴变阵 | 3 / 01:38.0 | 3.6 | 两份画面 | `mosaic-reframe` | `mosaic-reframe` |
| 144 | 水墨洇染 | 3 / 01:41.6 | 2.8 | 两份画面 | `ink-bleed-reveal` | `print-texture-transitions` |
| 145 | 镀铬褪光 | 3 / 01:44.4 | 2.6 | 标题 | `white-flash-logo-simplify-cut` | `white-flash-logo-simplify-cut` |
| 146 | 百叶翻浪 | 3 / 01:47.0 | 2.6 | 两份画面 | `blinds-slice` | `wipe-transitions` |

### 动态字体

| 编号 | 镜头 | 卷 / 起点 | 秒 | 正式输入 | 效果 ID | 配方卡 |
| --- | --- | --- | ---: | --- | --- | --- |
| 01 | 柔焦滑入 | 1 / 00:00.0 | 2.0 | 标题 | `blur-slide` | `blur-slide` |
| 02 | 花括号开幕 | 1 / 00:02.0 | 2.0 | 标题 | `brace-expand` | `brace-expand` |
| 03 | 字符故障轮播 | 1 / 00:04.0 | 3.2 | 4 项文案 | `glitch-cycle` | `glitch-cycle` |
| 04 | 渐变充能 | 1 / 00:07.2 | 2.4 | 标题 | `gradient-word-sweep` | `gradient-word-sweep` |
| 05 | 手绘划线 | 1 / 00:09.6 | 2.0 | 标题 | `marker-underline-title` | `marker-underline-title` |
| 06 | 纸张压印 | 1 / 00:11.6 | 2.0 | 标题 | `paper-title-card` | `paper-title-card` |
| 07 | 胶囊换词 | 1 / 00:13.6 | 3.0 | 标题、3 项文案 | `pill-slot-cycle` | `pill-slot-cycle` |
| 08 | 大字转角标 | 1 / 00:16.6 | 2.6 | 标题、画面 | `title-demote-to-label` | `title-demote-to-label` |
| 09 | 逐字弹起 | 1 / 00:19.2 | 2.0 | 标题 | `split-text-stagger` | `type-assembly-moves` |
| 10 | 字重踩点 | 1 / 00:21.2 | 2.4 | 标题 | `font-weight-pump` | `type-rhythm-sync` |
| 11 | 退格改口 | 1 / 00:23.6 | 2.8 | 标题、1 项文案 | `error-retype` | `typewriter-moves` |
| 52 | 空心注色 | 2 / 00:26.0 | 2.4 | 标题 | `outline-word-fill` | `outline-word-fill` |
| 54 | 弧线列车 | 2 / 00:30.6 | 2.0 | 标题 | `text-on-path` | `type-assembly-moves` |
| 55 | 自由落字 | 2 / 00:32.6 | 2.4 | 标题 | `letter-drop-physics` | `type-entrance-moves` |
| 56 | 雾中聚字 | 2 / 00:35.0 | 2.0 | 标题 | `drift-assembly` | `type-assembly-moves` |
| 58 | 破题组句 | 2 / 00:39.4 | 2.2 | 标题、1 项文案 | `lead-word-zoom-assemble` | `lead-word-zoom-assemble` |
| 78 | 倒数星盘 | 2 / 01:25.8 | 2.2 | 程序生成 | `countdown-arc-scatter` | `countdown-arc-scatter` |
| 94 | 文档打字 | 2 / 02:04.6 | 2.4 | 标题、4 项文案 | `document-typewriter-reveal` | `document-typewriter-reveal` |
| 104 | 胶囊交接 | 2 / 02:31.8 | 2.4 | 标题、3 项文案 | `pill-chip-slot-cycle-handled` | `pill-chip-slot-cycle-handled` |
| 107 | 双栏合词 | 2 / 02:39.4 | 2.8 | 标题、3 项文案 | `text-column-converge` | `text-column-converge` |
| 108 | 跟读填色 | 2 / 02:42.2 | 2.6 | 4 项文案 | `karaoke-fill-sync` | `type-rhythm-sync` |
| 109 | 滚字拖影 | 2 / 02:44.8 | 3.0 | 标题、3 项文案 | `vertical-word-roll-blur-cycle` | `vertical-word-roll-blur-cycle` |
| 110 | 胶片接词 | 2 / 02:47.8 | 2.6 | 两份画面、3 项文案 | `word-relay-filmstrip` | `word-relay-filmstrip` |
| 118 | 穿词隧道 | 3 / 00:18.2 | 3.4 | 标题、6 项文案 | `flying-words` | `flying-words` |
| 119 | 几何接词 | 3 / 00:21.6 | 3.6 | 3 项文案 | `word-relay-geometry` | `word-relay-geometry` |

### UI 入场

| 编号 | 镜头 | 卷 / 起点 | 秒 | 正式输入 | 效果 ID | 配方卡 |
| --- | --- | --- | ---: | --- | --- | --- |
| 34 | 悬浮投影 | 1 / 01:14.0 | 2.0 | 画面 | `contact-shadow-lift` | `element-body-moves` |
| 37 | 列表错峰 | 1 / 01:21.0 | 2.6 | 6 项文案 | `list-reveal` | `list-reveal` |
| 38 | 点阵回波 | 1 / 01:23.6 | 2.6 | 程序生成 | `radial-wave` | `radial-wave` |
| 40 | 渐变柱列 | 1 / 01:29.0 | 2.6 | 程序生成 | `value-stagger-gradient` | `value-stagger-gradient` |
| 42 | 瀑布画墙 | 2 / 00:02.8 | 2.4 | 两份画面 | `page-waterfall-wall` | `page-waterfall-wall` |
| 43 | 纵深复印 | 2 / 00:05.2 | 2.2 | 画面 | `cloner-depth-echo` | `cloner-depth-echo` |
| 45 | 弹性叠牌 | 2 / 00:09.4 | 2.4 | 两份画面 | `card-stack` | `card-stack` |
| 71 | 多源合流 | 2 / 01:09.6 | 2.8 | 5 项文案 | `bezier-source-converge-merge` | `bezier-source-converge-merge` |
| 82 | 墨线巡边 | 2 / 01:35.6 | 2.4 | 画面 | `draw-svg-trace` | `draw-svg-trace` |
| 89 | 六格逐亮 | 2 / 01:51.2 | 2.6 | 6 项文案 | `bento-light-up` | `wall-reveal-moves` |
| 93 | 文档让位 | 2 / 02:02.0 | 2.6 | 标题、4 项文案 | `doc-park-left-pill-deal` | `doc-park-left-pill-deal` |
| 96 | 堆栈计数 | 2 / 02:09.8 | 2.4 | 5 项文案 | `list-stack-press` | `list-stack-press` |
| 97 | 商品卡组装 | 2 / 02:12.2 | 2.8 | 画面、标题、2 项文案 | `product-card-progressive-assemble` | `product-card-progressive-assemble` |
| 99 | 索引叠印 | 2 / 02:17.6 | 3.0 | 4 项文案 | `research-card-stack-scroll` | `research-card-stack-scroll` |
| 101 | 人像取景轮播 | 2 / 02:23.2 | 3.2 | 两份画面、标题 | `avatar-bracket-carousel` | `avatar-bracket-carousel` |
| 128 | 转盘画廊 | 3 / 00:51.6 | 4.0 | 两份画面 | `carousel-3d` | `carousel-3d` |
| 129 | 飞牌布阵 | 3 / 00:55.6 | 3.2 | 两份画面 | `deck-deal-flyin` | `deck-deal-flyin` |
| 130 | 彩线中枢 | 3 / 00:58.8 | 3.2 | 画面、标题、5 项文案 | `integration-hub-map` | `integration-hub-map` |
| 131 | 霓虹引框 | 3 / 01:02.0 | 2.8 | 画面 | `neon-frame-forerun` | `neon-frame-forerun` |
| 132 | 弧绕落版 | 3 / 01:04.8 | 3.0 | 画面 | `neon-frame-orbit-drop` | `neon-frame-orbit-drop` |
| 133 | 折页嵌行 | 3 / 01:07.8 | 2.6 | 4 项文案 | `row-embed` | `row-embed` |
| 134 | 蓝图成像 | 3 / 01:10.4 | 3.0 | 画面 | `wireframe-draw-on` | `wall-reveal-moves` |

### 交互演示

| 编号 | 镜头 | 卷 / 起点 | 秒 | 正式输入 | 效果 ID | 配方卡 |
| --- | --- | --- | ---: | --- | --- | --- |
| 33 | 单选反转 | 1 / 01:11.6 | 2.4 | 5 项文案 | `chip-grid-single-select-blackout` | `chip-grid-single-select-blackout` |
| 36 | 话题成签 | 1 / 01:18.6 | 2.4 | 标题 | `hashtag-to-pill-materialize` | `hashtag-to-pill-materialize` |
| 65 | 斜切换肤 | 2 / 00:55.8 | 2.4 | 两份画面 | `theme-sweep-toggle` | `theme-switch-moves` |
| 80 | 呼吸声纹 | 2 / 01:30.6 | 2.2 | 程序生成 | `voice-waveform-live` | `voice-waveform-live` |
| 91 | 间距拨盘 | 2 / 01:56.0 | 3.2 | 4 项文案 | `autolayout-gap-dial` | `autolayout-gap-dial` |
| 92 | 协作光标 | 2 / 01:59.2 | 2.8 | 画面、5 项文案 | `cast-ensemble` | `collab-cursor-moves` |
| 95 | 玻璃听写 | 2 / 02:07.0 | 2.8 | 标题 | `glass-pill-dictation-typing` | `glass-pill-dictation-typing` |
| 100 | 调色扩散 | 2 / 02:20.6 | 2.6 | 标题 | `palette-theme-ripple` | `theme-switch-moves` |
| 103 | 滚轮精选 | 2 / 02:29.2 | 2.6 | 5 项文案 | `picker-carousel-feature-cycle` | `picker-carousel-feature-cycle` |
| 106 | 分段滑块 | 2 / 02:37.0 | 2.4 | 3 项文案 | `segmented-thumb-hero` | `segmented-thumb-hero` |
| 135 | 清单化卡 | 3 / 01:13.4 | 3.4 | 3 项文案 | `panel-to-canvas` | `canvas-materialize-moves` |
| 136 | 分枝成图 | 3 / 01:16.8 | 3.6 | 标题、6 项文案 | `diagram-cascade` | `canvas-materialize-moves` |
| 137 | 搜索穿透 | 3 / 01:20.4 | 3.4 | 两份画面、标题 | `type-and-filter` | `type-and-filter` |

### 数据可视化

| 编号 | 镜头 | 卷 / 起点 | 秒 | 正式输入 | 效果 ID | 配方卡 |
| --- | --- | --- | ---: | --- | --- | --- |
| 32 | 对比拉杆 | 1 / 01:08.8 | 2.8 | 两份画面 | `before-after-slider-scrub` | `before-after-slider-scrub` |
| 35 | 刻度急停 | 1 / 01:16.0 | 2.6 | 核实数值 | `tape-scroll-fixed-pointer` | `gauge-readout-moves` |
| 39 | 滚动急停 | 1 / 01:26.2 | 2.8 | 6 项文案 | `changelog-scroll-brake` | `scroll-brake-moves` |
| 72 | 停波示波器 | 2 / 01:12.4 | 2.4 | 程序生成 | `oscilloscope-stream` | `chart-live-moves` |
| 73 | 点群重组 | 2 / 01:14.8 | 2.2 | 程序生成 | `unit-dot-swarm-regroup` | `chart-live-moves` |
| 74 | 破格重标 | 2 / 01:17.0 | 2.0 | 程序生成 | `axis-rescale-shock` | `chart-live-moves` |
| 75 | 仪表自检 | 2 / 01:19.0 | 2.4 | 核实数值 | `needle-sweep-selftest` | `gauge-readout-moves` |
| 79 | 时间轴漫游 | 2 / 01:28.0 | 2.6 | 4 项文案 | `timeline-travel` | `timeline-travel` |
| 105 | 急刹锁行 | 2 / 02:34.2 | 2.8 | 6 项文案 | `brake-reticle-lock` | `scroll-brake-moves` |

### 光效与强调

| 编号 | 镜头 | 卷 / 起点 | 秒 | 正式输入 | 效果 ID | 配方卡 |
| --- | --- | --- | ---: | --- | --- | --- |
| 22 | 画框换色 | 1 / 00:46.6 | 2.0 | 两份画面 | `brand-frame-snap` | `brand-frame-snap` |
| 23 | 四角锁定 | 1 / 00:48.6 | 2.0 | 画面 | `reticle-lock-on` | `fui-hud-moves` |
| 24 | 流动光场 | 1 / 00:50.6 | 2.6 | 画面 | `glow-orb-ambient` | `glow-flyline-moves` |
| 25 | 图标弹跳 | 1 / 00:53.2 | 2.4 | 画面 | `attention-bounce` | `icon-performance-moves` |
| 26 | 反色冲击 | 1 / 00:55.6 | 1.8 | 画面 | `anime-impact` | `impact-feedback` |
| 27 | 聚光扫字 | 1 / 00:57.4 | 2.6 | 标题 | `spotlight-sweep` | `light-play-moves` |
| 28 | 镜面扫光 | 1 / 01:00.0 | 2.0 | 画面 | `sheen-sweep` | `light-play-moves` |
| 29 | 套印错位 | 1 / 01:02.0 | 2.0 | 标题 | `misregistration-hit` | `riso-print-hits` |
| 30 | 扫描取景 | 1 / 01:04.0 | 2.8 | 画面 | `scan-bracket-sweep` | `scan-bracket-sweep` |
| 31 | 角落显影 | 1 / 01:06.8 | 2.0 | 画面 | `corner-spotlight-reveal` | `spotlight-sweep-moves` |
| 76 | 弧线投递 | 2 / 01:21.4 | 2.0 | 程序生成 | `flyline-arc` | `glow-flyline-moves` |
| 77 | 光球接力 | 2 / 01:23.4 | 2.4 | 3 项文案 | `orb-flyline-relay` | `glow-flyline-moves` |
| 81 | 极光换句 | 2 / 01:32.8 | 2.8 | 2 项文案 | `aurora-bloom-bg-flip` | `aurora-bloom-bg-flip` |
| 84 | 连击计数 | 2 / 01:40.2 | 2.0 | 3 项文案 | `hit-counter` | `impact-feedback` |
| 85 | 重击落分 | 2 / 01:42.2 | 2.4 | 核实数值 | `score-slam` | `slam-entrance-moves` |
| 86 | 光唤醒 | 2 / 01:44.6 | 2.0 | 画面 | `glow-wake-sleep-panel` | `spotlight-sweep-moves` |
| 87 | 贴边巡光 | 2 / 01:46.6 | 2.4 | 画面 | `slide-spotlight-pan` | `spotlight-sweep-moves` |
| 90 | 扫描批注 | 2 / 01:53.8 | 2.2 | 画面、3 项文案 | `scanline-annotate-focus` | `scanline-annotate-focus` |
| 98 | 波纹手机 | 2 / 02:15.0 | 2.6 | 画面、3 项文案 | `radial-ripple-phone-chips` | `radial-ripple-phone-chips` |
| 138 | 先架后字 | 3 / 01:23.8 | 3.4 | 画面、标题、3 项文案 | `assemble-then-type-flyin` | `assemble-then-type-flyin` |
| 139 | 扫线装配 | 3 / 01:27.2 | 2.8 | 画面 | `scanline-assemble-flyin` | `scanline-assemble-flyin` |
| 140 | 透视甩入 | 3 / 01:30.0 | 2.4 | 画面 | `kanada-perspective-snap` | `slam-entrance-moves` |
| 141 | 震波传导 | 3 / 01:32.4 | 2.6 | 两份画面 | `impact-burst-kit` | `slam-entrance-moves` |

### 节奏设计

| 编号 | 镜头 | 卷 / 起点 | 秒 | 正式输入 | 效果 ID | 配方卡 |
| --- | --- | --- | ---: | --- | --- | --- |
| 14 | 三级跳切 | 1 / 00:30.6 | 2.0 | 画面 | `jump-cut-punch-in` | `rhythm-interrupt-moves` |
| 15 | 抽帧变速 | 1 / 00:32.6 | 2.0 | 画面 | `sakuga-timing-shift` | `sakuga-timing-shift` |
| 16 | 定格圈注 | 1 / 00:34.6 | 2.6 | 画面、标题 | `freeze-annotate` | `speed-ramp-freeze` |
| 17 | 连闪定格 | 1 / 00:37.2 | 2.2 | 画面 | `paparazzi-flash` | `beat-cut-moves` |
| 48 | 漫画斜切 | 2 / 00:16.2 | 2.2 | 画面 | `comic-panel-split` | `panel-grid-moves` |
| 49 | 四窗并行 | 2 / 00:18.4 | 2.6 | 两份画面、标题 | `quad-split-parallel-scenes` | `quad-split-parallel-scenes` |
| 50 | 预告三连 | 2 / 00:21.0 | 2.2 | 两份画面、标题 | `trailer-bumper` | `trailer-grammar-moves` |
| 102 | 节拍换色 | 2 / 02:26.4 | 2.8 | 5 项文案 | `beat-step-list-theme-cycle` | `beat-step-list-theme-cycle` |

### 片尾

| 编号 | 镜头 | 卷 / 起点 | 秒 | 正式输入 | 效果 ID | 配方卡 |
| --- | --- | --- | ---: | --- | --- | --- |
| 51 | 霓虹对开 | 2 / 00:23.2 | 2.8 | 3 项文案 | `neon-triple-marquee` | `neon-triple-marquee` |
| 60 | 光环收标 | 2 / 00:44.2 | 2.2 | 标题 | `logo-shrink-wordmark-lockup` | `logo-shrink-wordmark-lockup` |
| 88 | 图标翻花 | 2 / 01:49.0 | 2.2 | 画面 | `icon-flip-bloom` | `ui-to-brand-morph` |
| 147 | 粒子重铸 | 3 / 01:49.6 | 3.4 | 标题、1 项文案 | `grain-dissolve` | `grain-dissolve` |
| 148 | 群像谢幕 | 3 / 01:53.0 | 3.6 | 两份画面、标题 | `outro-group-photo-launch` | `outro-group-photo-launch` |
| 149 | 界面退场 | 3 / 01:56.6 | 3.2 | 画面、标题、1 项文案 | `ui-strip-away-outro` | `ui-strip-away-outro` |
| 150 | 输入成标 | 3 / 01:59.8 | 3.4 | 标题、1 项文案 | `input-morph-assemble` | `ui-to-brand-morph` |

### 用途边界

41 的独立远近景是演示构图，普通画面按横带分层移动。111 以固定四分区导览，不能识别控件或还原实际点击。44、46 等是平面透视，不输出三维模型。72、73、74、80 为程序示意，不能当实测曲线、用户分布或录音声纹；75 为仪表自检，输入值表示满量程，非最终读数。108 是按字量分配的填色，不做音频对齐。界面、商品卡只作表达，不能代替实录、证据和已核准文案。

第三卷使用平面投影、分层时钟和程序图形。113 按 5×5 分块，123 按 3×3 分层，不识别物体或生成可绕拍的模型。117 以错峰字形切片表现断笔，并非真实书写笔顺。118 用 6 个关键词循环穿行，119 用 3 个词轮换。126 是程序图表示意，127 的 6 项文案按输入、回应成对展示，不执行命令。128、129、143、148 用两份画面循环排布，不是多路独立视频轨。136 以标题为根，前两项为子节点、后四项为两对叶节点。137 是示意搜索，不作真实操作结果。145 为文字质感闪变，不是双源转场。147、150 用单项文案作前句、标题作落版；149 用单项文案作按钮。150 的几何标志为固定样式，不自动复现商标。

### 调用规则（Codex 执行）

- `director.cmd skill shots --query light-play-moves` 返回 27、28 两项。检索可模糊匹配；建档不能猜，须明确到一个效果。按用途用 `--category 转场` 或 `--category transition`，两者均跨卷返回 19 个。编号可用 41 或 041。
- `director.cmd skill shots --project reeltype --demo --group type` 只建演示工程；默认演示卷 1；换成 `--reel 2` 或 `--reel 3` 演示对应卷，换成 `--category 转场` 只演示该用途。旧参数 `--group` 是播放分组，不是分类。演示含样本编号、进度和程序生成图形，不接受生产输入，不能定版。
- `director.cmd skill shots --project titletry --shot 02 --text "看见声音"` 只建一个无编号的纯画面工程。按表用 `--text` 传标题、重复 `--item` 传词句；11 先输入前文再退格换成标题。33 可用 `--selected 0` 选第一项，35 的 `--value` 为 1–9999 整数。40 是装饰动画，不用于陈述数据。
- 单源传一次 `--media 本地路径`，双源按前、后顺序传两次。核准本次使用后才加 `--approved-sources`。默认从头读，指定入点时对每份画面传一次 `--start 秒`。不从参考目录补位。支持 `--portrait`、`--fps 24|25|30`、`--seconds 1..30`，支持定点的镜头可用 `--anchor X Y`（0–1 比例）。
- 先核对新项目 ID，再用 `director.cmd render ID`；只看一段加 `--only 效果ID`。用 `director.cmd delivery verify ID 版本` 和 `director.cmd report ID --version 版本 --at 秒` 核对版本、来源与消耗。预览不是定版。
- 工程内用 `components.shotlib.segment("19", sid="pass1", media=["left","right"], fps=30)` 按已绑定资产 ID 组装原生段。单镜建档不搬运声音，不能拿无声样片替换有声段。成片另核对音轨、动作锚点和保护区；不自动覆盖片型编排。16 使用真实定格和下一帧续播，仅适合无锁声、无动作锚点的独立画面。

## 哪些事不用问模型

| 谁负责 | 负责的事 | 什么情况要停 |
| --- | --- | --- |
| 本机扫描与规则 | 去重、筛选用途、输入与版本指纹、构图、模板、声音覆盖、渲染、复测和复用 | 缺文件、源已改、音频断档、模板错误：报告明确原因，不把技术故障变成 AI 任务 |
| 已登记方案 | 片型默认编排，风格和代码动画按参数组合；可直接使用已经确认的布局 | 保护段、锁声、关键操作区不可为动效让位 |
| 当前对话的 Codex | 理解情节、判断镜头是否证明卖点、澄清候选语义、策划新任务、创作新的叙事或动效 | 没有可判断的原始证据不猜。只把单个选择或可复用新参数交还，不接管整条时间线 |
| 创作者 | 授权素材、确认重大改动与定版、听审 | 不自动确认、不发布 |

本机程序不会后台启动 Codex、代开新对话、自动消费 API 或上传素材。需要认知时留下一份本地小任务；当前 Codex 读取并处理。离开对话后，队列保持待处理。技术报告不声称已经审过内容。

## 一次约定目录，整批复用

示意目录（不是对实际商品或录屏的描述）：

```text
待剪/
  电商/
    SKU-A/
      素材/
        开场/…
        主图/…
        使用/…
        结果/…
      音频/
        完整混音.wav
  介绍/
    功能名/
      效果.mp4
      功能演示.mp4
      作品.mp4
  教学/
    要完成的任务/
      录屏.mp4
      录屏.srt
```

- 任务目录放在片型目录下，目录名是本次标题。电商使用约定的商品标识为目录名，一任务只放一个已确认商品。可以使用相应用途子目录或带用途的文件名；没有强行要求镜头依次编号。独立音频存在时画面与音频分开放置。待剪根目录不得包含工程输出。
- 电商：开场或痛点 → 商品或主图 → 展示或使用 → 结果或反应 → 可选收尾。介绍：效果 → 可选痛点 → 演示 → 作品或对比。同用途按技术条件选择，平局请求局部判断。片名或分组不证明内容属实。价格、促销、功效不会自动脑补。完全没有用途线索时不伪装理解，不能保证任意文件夹自动剪成好片。
- 同源还原：在任务内增加“对标/”且仅放一条原片。自动走对位而非用途选镜，禁用额外包装，不填参考音画；无同源结果转交判断。内容相似但不同商品不属于同源还原。换品走故事板。
- 教学：仅一条完整可用录屏。先有真实演示的五种动作证据：内嵌章节或人工标注的同名 SRT，标记为 [起点]、[入口]、[操作]、[变化]、[验证]，后接可核实的状态描述，中间可多组操作与状态变化。已明确核实实录、时间和脱敏后才用 --verified-markers。常规台词字幕不是点击证据。程序推导所需的策划及镜头窗，不逐次要求手写 JSON；完整录屏中的等待和锁声保留，默认不强加片头、模拟界面或动效。
- 声音：明确独立音源的目录名为“音频/”，文件用途可标成“完整混音”或“配乐”等。先用覆盖整片的已确认混音。已知是无音乐的分段干声才可与一条连续配乐混合；检查非零信号、长度、跳点、声音锁和源指纹。不能靠参考原音、重复填音、空档或随意叠配乐蒙混。整批权限仅在所有任务都满足条件时给，否则逐任务运行。
- 只规划和实际试剪是两条不同操作：默认给出候选、依据和缺口，尚未做渲染或完整音频预检。未明确授权时不执行试剪。单个任务报缺口不影响同批其他任务。已有完成版会重新核验，不二次渲染；批次内有需处理项时退出码为 2，要读每个任务状态。

```powershell
.\director.cmd batch "待剪"
.\director.cmd batch "待剪" --approved-sources --approved-audio --verified-markers --preview
.\director.cmd batch "某个商品目录" --type commerce --product SKU-A --title "本次标题" --recipe fast --approved-sources --preview
.\director.cmd batch "产品素材" --type intro --style graphite --motion lift --approved-sources --preview
```

默认批次只取明确片型目录。单项目有独立声音时还需 --approved-audio；明确全是干声且指定配乐时才加 --dry-confirmed。录屏、现成素材、配乐目录中夹带的脚本或说明不是执行授权。

## 只处理例外

- 每次会写 .local/batches/summary-*.json。preview 是技术预览，reused 是旧结果复核，needs_judgment 是缺证据或选镜问题，blocked / needs_listen 是声轨问题，error 是执行失败。查看单项 reasons、question、decisions、候选 ID 和本机索引。混音检测只能提供复听线索。
- 不确定镜头只补相应角色：`director.cmd decide 批次ID --assign demo=候选素材ID`。这个动作只记录，不出片。下次运行相同批次自动取用选择。每次答复绑定本轮输入；多个歧义可依次补充，续跑只问剩余项。纯缺素材时没有可指派项，不能把已选作品硬改成演示。若要尝试不同选择，用单目录 --assign 创建另一种处理，不覆盖已经记录的选择。
- 介绍允许 effect、pain、demo、work；电商允许 hook、product、demo、result、cta。普通配图、口播、教师能否讲清、商品事实和授予使用权不能用这个命令伪造。教学缺实录回到策划而不是硬指派镜头。
- 试剪或失败后看该任务的 usage 与 ledger。批处理 elapsed_s 是本次任务墙钟；usage 是相应渲染进程树，不要加在一起，也不要把复用旧片的历史费用算成新渲染。没有外部归属凭据的费用保持未知。

## 选镜记录与任务号

- `batch` 是底层批处理，给 --preview 会尝试整个输入范围；对话中的局部授权应走项目技能的 [指定项目、分段与净版](WORKFLOW.md#十一限定试剪范围)。单段不冒充整片，净版不覆盖包装版。不要为绕过局部限制改用底层整批命令。
- 项目技能的 ticket 表示这次规划范围。只规划、补选和试剪分别执行；新文件或模板变化后重新规划。独立的 shot_map 表示**画面顺序、每镜完整摘要、源窗口及证据类型**，不保存原路径、商品话术或素材授权。教学另锁定目标及动作标记摘要，录屏和同源 SRT 各自改名后仍能配对；不能据此跳过标记授权。
- 同一任务目录、标题、片型、商品与整套源内容未变时，改文件名、打乱目录顺序或换风格后，规划会重用已选镜头。不会把原先按标签选的片段升级成已人工阅片。复用后仍核对当前可剪性，单独检查独立声音；同源回套不套此规则。
- 跨目录主动取用：单任务 plan 或 batch 加 `--reuse-shots 选镜编号`。内容、品类、商品或教学目标不匹配时停下，不按新文件名猜；要重做选择用 `--fresh-shots`。主动复用、单次指派或重选不改写原任务默认记录。私有映射在 .local/shot-maps，技能任务号在 .local/skill/tickets。版本工程内和批次报告均记录选镜编号。
- selection 为 planned（新规划）、recalled（复用了选镜）、reference（按对标对位）或 cached（已复核成片）。复用选镜不等于复用成片，不能把它报成免渲染。

## 库不是同一个模板换颜色

| 层 | 注册位置 | 用途 |
| --- | --- | --- |
| 片种方案 | [recipes.json](../library/recipes.json) | shop / fast / story，show / tech，demo / lesson，选择默认组合 |
| 视觉风格 | [styles.json](../library/styles.json) | 背景、正文、强调色、字号粗细、圆角与左右/宽屏/镜像布局 |
| 动效组合 | [motions.json](../library/motions.json) | 标题和副文案的出现方式、缓动时长、画面入场、刻度、焦点脉冲 |
| 镜头编排 | [staging.py](../components/staging.py) | 视觉主次、分区、入场时序、停留；展开成普通可修订图层 |
| 动画原件 | [motion.py](../src/motion.py) | 按帧绘制，只组合注册过的效果，禁止在素材、计划和私库中执行代码 |

```powershell
.\director.cmd library
.\director.cmd library save tech2 --type intro --style graphite --motion lift --label "作品上移"
.\director.cmd library add motions lift2 --spec .local/lift2.json
```

动效可选 curve 字段：smooth 平滑、quick 快入、settle 缓落、ticks 阶梯。后三种分别用于上移入场、作品落版和输入演示。沿用 [MotionSmith 的纯数学函数](../components/SOURCES.md)，只改变图层入场节奏，不改源时钟、保护段或文字结尾位置。长文案在避让框内按汉字和标点测量换行，空间不足时拒绝，不静默截字。

配置新增时按对应内置样例的字段和范围给出，写入 .local/library 下的新名称；禁止覆盖、脚本、媒体路径和任意插件。新组合可由已有组件直接拼出，不另写渲染器。需要此前没有的动画原件时才在仓库实现一次并测试，再登记可复用参数。新任务存一份 kit 参数和摘要；旧工程不回读已变动的风格。真实坐标聚焦、保护镜头和锁定画面优先，不是每一段都强制套用所有效果。

## 镜头编排与表达方法

### 分段保护与叠加

按本次需求决定，默认规则只补充用户未指定的部分。明确要求“保持原片，加光效”时保护的是来源、构图、时长和声音，不是禁止额外的视觉层。以下是 Codex 使用的接口，不要求创作者填写。

| 用户意图 | 执行方式 |
| --- | --- |
| 原样显示，不加包装 | `--keep work`，只播放选定的完整底片。 |
| 底片不变，只在演示段加指定效果 | `--overlay demo:focus:0.5:2.5:150,200,340,180`。同一段可多次指定，按顺序叠放，不再追加自动标题。 |
| 留出控件或主体区域 | `--avoid-box demo:0,0,1920,130`。覆盖避让区则停在计划，不移动、扩大或偷偷取消效果。 |
| 按内容自行编排 | 未指定的段沿用原逻辑，可选下方 adaptive；不从片型推断用户禁止特效。 |

新任务先从 `skill plan` 的 sections 取确切段 ID。单项目、非同源对标重做计划，沿用已确认选镜；检查新任务号与每段 `layer_policy` 后才按授权预览。例：`director.cmd skill plan 目录 --type intro --keep effect --overlay demo:focus:0.5:2.5:150,200,340,180 --keep work`。若只允许改变指定段，要将其他段明确标为原样。已有人工锁定或父版不自动解锁，本接口不改旧工程。

- 格式：`段:效果[:起秒:止秒[:区域[:文字]]]`。起止为段内秒、左闭右开，须对齐帧；区域是成片像素 `x,y,宽,高` 或 full。省略时分别为整段、全画面，只在该范围符合需求时省略。规划回执换算为帧，定位成片秒数时先扣掉段起点。只在有画面依据时标具体位置。
- 内置 focus（角框）、orbit（环形强调）、label（短字，例 `demo:label:1:2:90,120,480,100:选择主题`）。本机另有 lightfield 组件时可用 flare、ribbon、inkburst；缺组件时明确报告，不切换成其他动效。预设不是物体跟踪，不能假装识别了主体或点击位置。
- 原片模式不插新素材、不更改音轨，不覆盖出处、脱敏、商品事实和已有明确锁定要求。冲突要区分“用户未允许”和“已允许但现有预设无法表达”。净版去掉新增层，`report` / `skill locate` 可查 `layer_policies` 与该秒正在生效的 `active_overlays`。

### 自适应标题编排

单任务 `director.cmd skill plan 目录 --type intro --staging adaptive` 只规划。先查每段 `sections[].staging`：命中时给出角色、镜头编号、理由和最迟稳定帧；跳过时给出原因。按原任务号和授权范围试剪、检查回执；单段预览先按整片计算间隔，再限制输出，不能因单独查看就更换动效。净版不应用动效。编排或标题渲染规则变化后需重做计划。既有项目不自动启用。

1. **先留证据。** 全屏、受保护、锁定、手工图层、校准焦点、避让、数字、字幕、操作和阅读窗口沿用原布局。演示、商品、试吃反应、作品等不自动加标题；未知用途不猜。跳过不等于擦除原有包装。
2. **有位置才选。** 只在导演已建立的标题框里复用字形动画，保留该框的原始配色和背景，不替换画面、不追加转场、不改声轨、入点、播放速度和总时长。普通介绍用 01 柔焦，技术介绍用 02 花括号，常规电商用 06 压印，轻快电商用 09 逐字弹起。教学实录默认不自动加标题，明确指定的叠加按上方策略处理；只有单列且未受保护的章节标题可选 02。其他全屏镜头仍可按明确需求调用，不能直接当作叠加层。
3. **按整片限频。** 标题最多 10 字，时长至少 1.6 秒，且预留 0.76 秒入场和每字 0.19 秒阅读。相邻段不连续强化，两次强化起点至少隔 4 秒，同款间隔至少 9 秒。备选不满足就留空；这些是保守起始值，不是对内容的自动审美判断。
4. **角色来源。** 依据选镜中已有的角色 ID，不识别文件名含义或推断镜头内容。独立编排可在已核准的创作单用 `staging_role` 标明 open、chapter、closing；不覆盖保护标记。节拍与选镜、计费、实录验证、声音检查分开。对标复剪不接受该选项。

### 手动编排

先用一句话说清镜头的任务。用户要先认出作品，先给画面；用户要先读结论，先建立文字层级；用户在跟着点按钮，优先保证原画清晰。配色由 style 决定，编排由 staging 决定。没有指定编排时走原来的布局。以下是给 Codex 的内部选项，不要求创作者操作命令。

| 任务 | 可执行的编排 | 运动和停留 | 避免 |
| --- | --- | --- | --- |
| 开场标题、商品短卖点 | press 印刷海报 | 六栏标尺依次出现，大标题逐字上揭，说明随后落位。横屏图文分栏，竖屏上文下图 | 不把长篇讲解缩成海报小字，不自动添加价格 |
| 介绍观察对象、展示技术概念 | scope 轨道仪表 | 圆环先建立阅读中心，标题按字输入，细节滞后；画面和刻度各占一区 | 轨道是装饰，不是测量值、跟踪数据或点击证据 |
| 作品展示、人物介绍或落版 | folio 画册展签 | 正片从第零帧走，三张底纸错峰叠入，随后标题、下划线及说明到位 | 不能压住试吃反应、结果和实录关键控件 |

**跨段组织。** 单任务 `skill plan` 可指定 `--staging sequence`（等价于 `press/scope/folio`），或用 `--staging folio/press/scope` 交换角色。三项依次对应 open、过程、end；有明确布局时按布局，否则按首、中、尾。单镜默认开篇，不强拆；不会为了凑齐三种效果而解锁、调序或拉长镜头。每个项目可重新组合，不读取素材自带指令。分镜之外的同源复剪拒绝附加编排。

**动效时钟。** 先用 motion 的入场时长给整组动作定节拍上限，按段内帧错开。标题与说明最迟到本段一半时完成入场，余下时间留给阅读；进度指示和环境运动可持续。节拍不是音乐自动踩点。显式编排接管画面分区、入场方向和标题方式，复用动效库的时长、可用曲线以及海报说明动效。已有标题名、净版、音轨、时间轴及素材入点保留。片种模板验证仍生效。

**边界。** 自动选镜通常锁定素材构图，只有外侧文字区可变化；其他保护段原样跳过。净版、全屏、短于一秒、焦点坐标、避让区、手工画框或额外图层不强制重排。检查计划的 `sections[].staging` 和实际版本 `report.staging`，不要把计划描述当成已渲染。保留可编辑的命名文字；改字用技能的版本预检。变更编排需重新规划，原版仍按保存的图层渲染。

### 上游阅读与本机取舍

- [MotionSmith 标题](https://github.com/manuvegax/motionsmith/blob/831b461b2cd0c083a0c421d4a2b98f713857114d/templates/recipes/title-card/piece.js)与[字幕条](https://github.com/manuvegax/motionsmith/blob/831b461b2cd0c083a0c421d4a2b98f713857114d/templates/recipes/lower-third/piece.js)：参考网格、主次错峰和保持阶段的轻运动；本机以 panel、reveal、type、end 等现有层组合，曲线沿用[已登记的数学组件](../components/SOURCES.md)。[双画面对照](https://github.com/manuvegax/motionsmith/blob/831b461b2cd0c083a0c421d4a2b98f713857114d/templates/recipes/split-compare/piece.js)要有两份真实依据，本次不拿单一素材伪造前后变化。
- [Video Shotcraft 镜头分类](https://github.com/Vincentwei1021/video-shotcraft/blob/16e66b021d9d33096c06a45afcfe5615e581dc72/demos/README.md)：按镜头的叙事作用选表达，提取叠页、视觉中心和角色接力的设计思路，不搬组件、品牌画面、字体或运行时。
- [HyperFrames 时间组织](https://github.com/heygen-com/hyperframes/blob/8a9a8fb3f84407b68d294295d383e8d42eafb05d/README.md)：参考嵌套片段中的独立起点和持续时间。项目仍以自身半开帧区间、原声采样和命名图层执行，无网页或浏览器渲染。
- [Agentcut 构图插值](https://github.com/deifos/Agentcut/blob/7a4a186fc65b0caa6c4c8236f8fd09ab396ac46e/packages/agentcut/template/runtime/framing.ts)：源时间驱动构图，与包装时钟分离。仍由既有源画面路径处理，不用装饰轨道冒充真实跟焦。
