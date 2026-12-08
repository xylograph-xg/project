# 文献阅读工作台

通过 [paper 阅读启动器](../../paper/workbench/commands/启动文献工作台.command) 打开目录、手选上传 PDF、阅读原文、标记已读或保存个人备注。后台服务复用同一端口及访问记录。

- [workbench](workbench/README.md) 提供页面、访问控制和启动入口。
- [reading](reading/README.md) 提供本地 PDF 入库、出版商题名字符实体核对、种子登记、阅读状态和带版本的备注。
- 从 paper 工作区运行 `python -m maintenance.test_runner --project reading --project workbench`，分别发现[入库测试](reading/tests/)和[网页测试](workbench/tests/)。使用可导入同一工作区 core、fetch、read、reading、workbench 的 Python 3.11+ 和 PyMuPDF。

调用 `reading.api.library_index__rebuild(folder, items=(), *, jobs=None)` 可根据原文指纹和发布记录配对精读 PDF，将网页索引原子更新到任务目录相邻的 library-reader 运行目录。扫描与[手选精读发布](../../paper/manual_cards/library.py)共用此入口。

阅读索引按每篇的简称呈现。原文、精读与数据包使用文件版本链接，页面会检查更新并保留选中的文献和阅读模式。在「仅精读」或「原文对照」中点「全屏阅读」可收起页面工具栏，右下角可退出。内嵌 PDF 请求隐藏自带工具栏，需要打印或下载时可选「单独打开」。本机登录后的编辑服务由[手选制卡项目](../../paper/manual_cards/README.md)提供。

[手选制卡扫描器](../../paper/manual_cards/intake.py)复用阅读资产过滤、补件文件名识别及校验归档接口。补件和精读稿跳过原文登记。

本机阅读页的「改名与编辑」可修改文献显示名和精读首页小结，保存后按篇目标识继续打开该篇。
