# Project

项目的公开源码，可在 GitHub 中直接浏览。

- [beamer](beamer/) · 燕园 Beamer 演示模板
- [fomula](fomula/) · OLED 公式图谱与理论研究工具
- [paper](paper/) · 文献获取、阅读与 OLED 公式处理
- [plot](plot/) · 绘图与光谱分析应用
- [tools](tools/) · 工具登记、跨项目接口与双向引用检查
- [oled_doi_downloader](oled_doi_downloader/) · 按 DOI 下载文献
- [oled_literature_traverser](oled_literature_traverser/) · 从种子 DOI 遍历相关文献

克隆整个仓库后，从根目录运行 `python3 tools/tool_registry/check_links.py` 检查工具关系。文献、运行数据库、浏览器登录状态、审批回执、第三方抓取工具实现与本地安装包由运行方单独配置。配置中的 `~/process/paper/archive-volume` 指向运行方选定的归档盘。
