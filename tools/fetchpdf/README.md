# fetchpdf

按 DOI 查找并下载原文。此目录维护 paper 固定使用的上游版本 0.1.2，许可证为 MIT。版本、提交和运行限制见[来源记录](upstream/UPSTREAM.json)和[许可证](upstream/LICENSE)。本机完整实现位于 `upstream/`，公开合并版只收录来源和许可证。

从 paper 根目录查看上游命令参数：

```sh
PYTHONPATH=../tools/fetchpdf/upstream fetch/environments/fetchpdf/bin/python -m fetchpdf --help
```

生产调用走 [paper 拉取适配器](../../paper/fetch/fetchpdf_bridge.py)，接收 DOI、目标文件等 JSON 输入，输出路径、来源及请求统计。下载会访问网络并写入指定文件。未取得原文时返回空路径。适配器继续执行公共地址、TLS、Cookie、体积及超时检查。独立使用需要 Python 3.10+ 和上游声明的依赖。
