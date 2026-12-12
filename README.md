# Project

项目的公开源码，可在 GitHub 中直接浏览。

- [ChemEvidence](ChemEvidence/)
- [ChemRuntime](ChemRuntime/)
- [MDWorkbench](MDWorkbench/)
- [MolRegistry](MolRegistry/)
- [QuantumLab](QuantumLab/)
- [beamer](beamer/)
- [fig](fig/)
- [fomula](fomula/)
- [host](host/)
- [nn](nn/)
- [oled_doi_downloader](oled_doi_downloader/)
- [oled_literature_traverser](oled_literature_traverser/)
- [paper](paper/)
- [plot](plot/)
- [reasoning](reasoning/)
- [tools](tools/)

克隆整个仓库后，从根目录运行 `python3 tools/tool_registry/check_links.py` 检查工具关系。文献、运行数据库、浏览器登录状态、审批回执、第三方抓取工具实现与本地安装包由运行方单独配置。配置中的 `~/process/paper/archive-volume` 指向运行方选定的归档盘。

## 外置测试

公开快照自带测试源码。按项目说明准备依赖和测试数据后，直接运行原测试命令即可。
