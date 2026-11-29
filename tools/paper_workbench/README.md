# 文献阅读工作台

通过 [paper 阅读启动器](../../paper/workbench/commands/启动文献工作台.command) 打开目录、手选上传 PDF、阅读原文、标记已读或保存个人备注。后台服务复用同一端口及访问记录。

- [workbench](workbench/README.md) 提供页面、访问控制和启动入口。
- [reading](reading/README.md) 提供本地 PDF 入库、种子登记、阅读状态和带版本的备注。
- 从 paper 工作区运行 `python -m maintenance.test_runner --project reading --project workbench`，分别发现[入库测试](reading/tests/)和[网页测试](workbench/tests/)。使用可导入同一工作区 core、fetch、read、reading、workbench 的 Python 3.11+ 和 PyMuPDF。

调用 `reading.api.library_index__rebuild(folder, items=(), *, jobs=None)` 可根据原文指纹和发布记录配对精读 PDF，将网页索引原子更新到任务目录相邻的 library-reader 运行目录。扫描与[手选精读发布](../../paper/manual_cards/library.py)共用此入口。

阅读索引按每篇的简称呈现，提供精读 PDF 链接。本机登录后的编辑服务由[手选制卡项目](../../paper/manual_cards/README.md)提供。
