# tools/doc-export · Markdown 导出 Word / PDF

把本仓库的 Markdown 文档导出为 `.docx` 或 `.pdf`，图片会真正内嵌进文件，不依赖外部 assets。

## 依赖

- `md_to_docx.py`：`python-docx`
- `md_to_pdf.py`：`python-docx`，以及 Windows + Microsoft Word（`pywin32`）或 LibreOffice（`soffice`）

```powershell
py -3 -m pip install python-docx pywin32
```

## 导出 Word

```powershell
python tools/doc-export/md_to_docx.py docs/bringup/02-舵机-配置与校准.md
python tools/doc-export/md_to_docx.py docs/policy/上板测试记录.md -o docs/manual_pdf/上板测试记录.docx
python tools/doc-export/md_to_docx.py docs/bringup --table-pagination keep
python tools/doc-export/md_to_docx.py --print-config
```

不带参数时读取脚本同目录的 `md_to_docx.json`（本仓库没有预置；需要时自己建一份，或用 `--config`）。配置优先级：命令行 > `MD_TO_DOCX_*` 环境变量 > 配置文件 > 内置默认值。

## 导出 PDF

```powershell
python tools/doc-export/md_to_pdf.py                 # docs/ 递归，输出 docs/manual_pdf/
python tools/doc-export/md_to_pdf.py docs/bringup    # 指定目录
python tools/doc-export/md_to_pdf.py a.md b.md -o out
python tools/doc-export/md_to_pdf.py --keep-docx     # 保留中间 docx
```

默认按 `docs/` 递归导出；如果机器上同时有 Word 和 LibreOffice，脚本优先用 Word COM。

## 支持的 Markdown

标题、表格、列表、引用、围栏代码块、`**加粗**`、`*斜体*`、行内代码、删除线、`<br>`、Markdown 图片语法和 `<img>` 都会转换；`<div align="center">` 内的文字居中，单独一行加粗会当作副标题。脚注、参考式链接和复杂 HTML 只保留文字。图片路径相对于 Markdown 文件解析。
