# 燕园 Beamer

编辑 [main.tex](main.tex) 的标题、署名、章节和正文，然后在项目目录运行：

```sh
./build.sh
```

[设计稿 PDF](../../process/beamer/build/main.pdf) · [放映稿 PDF](../../process/beamer/build/presentation.pdf) · [设计稿总览](../../process/beamer/build/preview.png) · [放映稿总览](../../process/beamer/build/presentation-preview.png) · [比较三个上游样例](../../process/beamer/references/comparison.png)

## 设计稿与放映稿

直接编译 [main.tex](main.tex) 得到设计稿。正文标题显示版式名称，色框显示各区域的尺寸和用途。蓝色表示图片，绿色表示文字和图注，紫色表示公式、数据或观测项，橙色表示结论或判据，蓝灰色表示参考文献。各框附文字标签。

在同一个 `frame` 中编辑真实内容，再编译 [presentation.tex](presentation.tex) 即可放映。两个入口共用排版和内容，构建脚本一次生成两份 PDF。主题默认使用放映模式。新增自定义区域可写成 `\YanYuanRegion{YanText}{说明}{实际内容}`，标题可用 `\YanYuanView{版式名称}{放映标题}`。

## 制作报告

封面、正文和结束页统一采用 16:9 画幅，样稿包含封面、十四种正文版式和三张结束页。主曲线来自时间常数为 4 微秒的单指数模型，残差示例用 3 微秒模型与它对照。封面上的姓名和单位可直接替换，日期通过 `\today` 取本次编译当天。新的正文页沿用标准 Beamer 写法：

```tex
\section{实验结果}
\begin{frame}{本页最希望听众记住的结论}
  在这里写正文，也可以用 \includegraphics 插图。
\end{frame}
```

[个人主题](beamerthemeYanYuan.sty)集中设置配色、页边距、标题、内容块和页脚。正文采用 H 组的章节名称与导航圆点。当前页用实心圆标出。章节导航向内收进，墨色常规字重的页标题下沿用 G 组的浅灰细线，页底以物理学院标识、细线和页码收尾。正文主红取自 C 组预览（`#920F14`）。封面使用 H 组校标、原版红色、Madrid 圆角阴影标题框和 TeX Gyre Termes X 字体，顶部校标下依次排入标题、姓名、分行的院系与校名、日期，整组居中并略向下移。[查看 H 原版与当前封面对照](../../process/beamer/build/cover-comparison.png)。用 `\titlegraphic` 更换标识。复制主题、两个入口文件和 [assets](assets/) 到其他目录也可使用；编译器选 XeLaTeX，需有 Beamer、ctex、Fandol、TikZ、newtx 和 booktabs。本机[构建入口](build.sh)用 latexmk 自动补齐页码。

每次构建在两份 PDF 的末尾生成三张 16:9 结束页，由 `\YanYuanClosingOptions` 一次插入。末三页依次为深蓝光电器件、红带校徽和校园照片。正文页码独立计数。面试式和答辩式的校名、署名与日期在 TeX 中排版。[三种结束页预览](../../process/beamer/build/closing-options.png)

第一种结束页的[可编辑 SVG](assets/closing.svg)来自[用户提供的原图](../../process/beamer/references/closing-original.svg)，署名区使用英文院校名称。编辑 SVG 后，按 640 × 360 CSS 像素、零页边距导出并更新配套的[矢量 PDF](assets/closing.pdf)，再运行构建脚本。[查看结束页](../../process/beamer/build/closing.png)

### 区域大小和文献引用

正文短段落可用 `\YanYuanRegion[11mm]{YanText}{证据说明}{实际内容}` 指定最小高度，较长内容按实际高度展开。证据行默认 11 mm，三步流程的说明区默认 32 mm。调整高度时同时检查放映稿。图片仍等比内接。

在需引用的公式、图或段落下使用 `\YanYuanCitation{编号}{文献信息}`。可放在全宽正文或某一栏内，随所在栏宽换行。例如 `\YanYuanCitation{1}{寿命定义见 J. R. Lakowicz, \textit{Principles of Fluorescence Spectroscopy} (2006).}`。正式页保留浅灰底文献条，文字字号为 8.3 pt，标题或期刊可加 `\href{DOI 链接}{文字}`。示例编号按页独立填写。

### 左图右解

左侧透明图片区占正文宽度的 58%、页面高度的 54%，右栏占正文宽度的 37%。图片等比缩放，宽或高先触及区域边界时停止，另一方向的留白均分。PDF 插图保留矢量，PNG、JPEG 保留原图宽高比。图片文件自带的白边也计入尺寸。

```tex
\begin{frame}{本页结论}
  \begin{YanYuanFigureText}{\includegraphics{assets/result.pdf}}
    \textbf{读图要点}\par\medskip
    在此解释图中的趋势、数值或实验条件。
  \end{YanYuanFigureText}
\end{frame}
```

示例页在同一图片区中载入[可编辑的衰减曲线](assets/decay-curve.tex)。正文中文使用微软雅黑，英文和数字使用 Times New Roman。系统需可用这两种字体；在 macOS 上，构建脚本也会查找本机 Microsoft Office 自带的微软雅黑。[正文样稿](../../process/beamer/build/combined-body.png) · [字体技能](.agents/skills/yanyuan-beamer/SKILL.md)

### 其他正文版式

复制 [main.tex](main.tex) 中相应的完整 `frame`，再替换图片、文字或数据。以下页号含封面。[双图、流程、通栏和数值预览](../../process/beamer/build/layout-gallery.png)

| PDF 页 | 版式 | 可替换内容 |
| --- | --- | --- |
| 3 | 双图对照 | `\YanYuanFigurePair{左图}{左图注}{右图}{右图注}`，两张图独立等比缩放。 |
| 4 | 公式推导 | 标准展示公式配 Beamer 的 `block` 解释参数或读数。 |
| 5 | 三步流程 | `\YanYuanThreeSteps{标题一}{说明一}{标题二}{说明二}{标题三}{说明三}`。 |
| 6 | 三线表 | 在 `tabular` 中替换表头和数据行，在表下写实验判据。 |
| 7 | 通栏主图 | `\YanYuanWideFigure{图}{图下解释}`，适合横向时间序列或光谱。 |
| 8 | 关键数值 | `\YanYuanResult{数值和单位}{指标名称}{结论}{依据或条件}`。 |
| 9 | 一主两辅 | `\YanYuanFigureDetail{主图}{右上图}{右下图}`，适合并列展示主结果与两张辅助图。 |
| 10 | 证据清单 | 每个 `\YanYuanEvidenceRow{观测项}{说明}` 对应一行，可增减行数。 |
| 11 | 两种解释与判据 | `\YanYuanAlternatives{解释一}{说明一}{解释二}{说明二}{区分条件}`。 |
| 12 | 装置图与三段解读 | `\YanYuanNotesFigure{装置图}{实验目的}{观测与解释}{量级或收获}`。 |
| 13 | 三栏机制与逐栏引文 | 在 `columns` 中放三次 `\YanYuanCitedColumn{图}{说明}{文献编号}{文献信息}`。 |
| 14 | 同坐标四图对照 | 两行 `\YanYuanPlotRow[行高]{左图}{右图}`，适合在同一数据坐标下比较四种处理方法。 |
| 15 | 分步波形与公式 | `\YanYuanPlotDerivation{波形图}{参数换算}{构造公式}{读图提示}`。 |

[光学组样页](../../process/beamer/build/optics-layouts.png) · [个人报告正文改编对照](../../process/beamer/build/personal-layouts.png) · [讨论页的设计稿与放映稿对照](../../process/beamer/build/design-comparison.png)

## 个人报告来源

- [自我介绍](../../data/报告/自我介绍-肖严浩_副本.pptx) 第 6 页提供装置图和分段说明结构，第 9 页提供整页短引文的位置，第 11 页提供校徽叠压红带、双侧云纹和中英致谢的构图。装置示意和云纹取自原文件。
- [毕业答辩](../../data/报告/毕业答辩-肖严浩.pptx) 第 3 页提供三种机制逐栏对比、各自标注文献的结构。样稿用 TikZ 重画简化能级示意。第 18 页提供校园照片和居中致谢构图，第 19 至 22 页属于补充内容。校园照片取自原文件。

- [光学组补充报告](../../data/报告/光学组-补充.pptx) 第 15 页用同一坐标和频率标记比较四种谱估计，第 24 页用共用时间轴的三层波形解释 Morlet 小波构造。四张频谱按原图分面拆出，可单独替换；波形采用原图，旁侧公式用 TeX 排版。

## 风格来源

| 原始仓库（固定版本） | 本地样例 | 本主题的取舍 |
| --- | --- | --- |
| [inFaaa/PKU-Beamer-Theme](https://github.com/inFaaa/PKU-Beamer-Theme/tree/bdec7b9a8102a019ffdff670b3f96469ffb094ae) | [答辩示例](../../process/beamer/references/PKU-Beamer-Theme/How_to_do_pku_beamer_theme.pdf) | 早期参考。可用 `\section[短名]{全名}` 缩短导航。 |
| [AllenYolk/metropolis-pku](https://github.com/AllenYolk/metropolis-pku/tree/78b73a5531098be5d990c636b72918f9e0d19c29) | [Metropolis 示例](../../process/beamer/references/metropolis-pku/demo.pdf) | 早期页脚参考。 |
| [rexera/minimalist-pku-beamer-2026](https://github.com/rexera/minimalist-pku-beamer-2026/tree/0d8daf5e9ff3022bb7933e4d07ce9205532749d7) | [三线表样例](../../process/beamer/references/minimalist-pku-beamer-2026/docs/preview-table.png) | 正文沿用主红和蓝色内容块；校名组合图取自该版本的 Figures 目录，附[上游许可](assets/LICENSE)。 |
| [H · gaokai320](https://github.com/gaokai320/pku-beamer-template/tree/b0b5e0426e3cf9176583e80564af91b5d82bcbbe) | [章节导航示例](../../process/beamer/references/gaokai320--pku-beamer-template/PKU_beamer_template.pdf) | 采用原版圆角阴影标题框与[校标](assets/pku-h-logo.png)，附[上游许可](assets/LICENSE-H)。正文用章节圆点导航。 |
| [G · zhaorui-bi](https://github.com/zhaorui-bi/Awesome-PKU-SEE-Beamer/tree/29fcb9d3e518facd463e36f84c2735fe59295da5) | [细线分隔示例](../../process/beamer/references/zhaorui-bi--Awesome-PKU-SEE-Beamer/Template.pdf) | 白底、标题下的细线分隔、页底学院标识与页码。 |

参考仓库按上述提交保存在 [references](../../process/beamer/references/)。[数据反向索引](../../process/beamer/reverse-index.json)记录本机的样例、结果和工具链来源。


[物院标识](assets/pku-physics.png)取自[学院官方信纸](https://www.atmos.pku.edu.cn/bgfw/zhfw1/130029.htm)左上角，保留校徽和中英文院名。可核对[信纸原件](../../process/beamer/references/physics-letterhead.pdf)和[正文预览](../../process/beamer/build/combined-body.png)。

## 从提纲到可视化微调

在本项目用 `$beamer-outline` 根据材料、场合与时长制作逐页提纲。它会标出每页论点、证据出处、模板与槽位、预计用时和待补材料。[提纲技能](.agents/skills/beamer-outline/SKILL.md)

双击[微调面板](微调面板.command)打开本地编辑器。左栏选页，中央点选后拖动图文区域，右栏可精确输入毫米偏移、等比缩放、放映标题和说明文案。可对整条标题或整个说明区单独设置字号（pt）、字重和字形，也可只恢复原格式并保留改过的文字。用“保存并编译”生成两份 PDF，面板随即显示正式排版。说明区的纯文本替换可恢复为源码中的原有格式。封面和结束页供预览，正文的图、公式和表格可移动及整体缩放。[面板预览](../../process/beamer/build/editor-preview.png)

调整保存在报告源码旁的 `visual-adjustments.tex`，可随报告版本管理。新报告为各正文 frame 取稳定的 `label` 并沿用主题区域接口；区域序号和用途共同构成标识，重新拆分区域后核对原有调整。复制为相邻项目时保留 [panel](panel/)、启动文件、构建脚本和素材，运行结果默认存入对应项目名的 process 目录。面板使用 PyMuPDF（默认解释器为个人 venv，可用 `YANYUAN_PYTHON` 指定），与 Plot 共同调用[可视化面板包](../tools/visual_panel/README.md)。
