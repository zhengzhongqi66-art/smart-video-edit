# 从镜头到画面

[镜头图鉴](../docs/GALLERY.md) · [字体与风格](../library/README.md) · [组件测试](../tests/README.md)

| 想查什么 | 从这里开始 |
| --- | --- |
| 如何标注完整段、分配多版镜头 | [建库与标注](pool_cli.py) → [按源区间分配](shotpool.py) |
| 标题如何汇聚、引导线如何绘制 | [动效命令](flow_cli.py) → [轮廓与轨迹](flowfx.py) |
| 已提供的演奏和谱源怎样对齐 | [时间对齐](music_sync.py) → [谱带绘制](scoreflow.py) |
| 某个镜头如何构图、转场 | [镜头目录](shotlib.py) → [绘制入口](shotpaint.py) |
| 字体缺字、字重、文字绘制 | [字体校验](typefaces.py) → [画布](canvas.py) |
| 逐字动画、蒙版与混合效果 | [场景参数](scene.py) → [局部效果](scene_fx.py) → [逐帧合成](scene_paint.py) |
| 路径跟随、粒子与景深 | [矢量路径](vector.py) · [光学效果](optics.py) |
| 画面跟踪、声音驱动、变速 | [素材分析](drivers.py) · [时间与数值计算](bridge.py) |

挑效果先看[镜头图鉴](../docs/GALLERY.md)。复用或分发组件前请核对[来源和许可](SOURCES.md)。
