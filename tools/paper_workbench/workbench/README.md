# workbench

[桌面入口](../../../paper/workbench/commands/启动文献工作台.command) 使用宿主工作区及配置。也可运行 `python -m workbench.workbench_service --config 配置文件 --no-browser`。默认端口 8767，`--port` 可覆盖。前台嵌入入口为 `workbench.api.web__serve(config, config_path, port, open_browser)`。

服务只监听 127.0.0.1。启用 Tailscale 时沿用配置的私有 Serve 端口。免口令访问须满足本机或受信代理身份及 Host 检查，写入须同源。口令模式通过启动链接或输入口令登录。访问记录及轮转日志写入 catalog 同级目录。

| 操作 | 接口 |
| --- | --- |
| 浏览、分页、搜索 | `GET /api/state?tab=manual&q=关键词&offset=0&limit=50`，范围支持 all、manual、originals、read、seeds、pending |
| 打开原始文件 | `GET /asset?id=论文ID`，支持 `file=source.pdf` |
| 手选 PDF 直接入库 | `POST /api/import-selected`，请求体为 PDF，归档并登记后返回 id、state 和 detail |
| 读取及保存阅读记录 | `GET /api/reading?id=论文ID`、`POST /api/reading`，修改备注携带 note_version，冲突返回 409 |
| 访问与服务识别 | `POST /api/session`、`GET /api/workbench-health` |
| 手动获取清单及 Finder 定位 | `GET /export/manual.csv`、`POST /api/reveal-local` |
| 向宿主已有导入队列提交 | `POST /api/import?id=论文ID`、`POST /api/import-batch`、`POST /api/bind-upload`，沿用 job_id 或待人工绑定的 upload_id |

[Python 接口](interface.json) · [入库及阅读包](../reading/README.md) · [测试](tests/)
