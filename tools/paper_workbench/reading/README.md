# reading

在同一工具目录中以 `import reading` 使用。[公开接口](interface.json) 保留 `manual_literature__run_once(catalog, config)`、`reading_library__reading(catalog, pid)` 和 `reading_library__update(catalog, pid, patch)`。

- 从[原启动器](../../../paper/workbench/commands/启动文献工作台.command)传入 `--scan --config 配置文件`，按 manual_literature 中的 directory、seed_directory、storage_directory、seed_storage_directory 扫描一次。开启 keep_seed_originals 时种子 PDF 留在原目录，并更新原文索引。普通 PDF 归档，DOCX 仅用于识别已登记文献。每项结果写入 catalog 旁的 manual-literature-status.json。
- 单文件手选接口 `manual_literature__import_selected_pdf(catalog, config, path)` 与网页手选上传使用同一入库逻辑。解析使用当前 Python 或显式的 manual_literature.pdf_python。新文件需要唯一 DOI 或 arXiv 标识。已有同身份的其他版本保留原文绑定，回执说明版本差异。
- 手选身份沿用 manual_seed_roots，入库凭据沿用 manual_literature_items。个人阅读数据沿用 paper_reading_state。同一备注版本只允许一个实际变更成功。
- PDF 校验与内容寻址归档使用 core 的 validate_pdf、pdf_dois、verify_identity、store_asset。手选根登记和谱系由 fetch 提供。[read 工具](../../read/README.md) 的 atomic_io__atomic_text 写种子目录原文索引。独立解析 PDF 的入口为该工具的 parser__parse_pdf。

[网页工作台](../workbench/README.md) · [测试](tests/)
