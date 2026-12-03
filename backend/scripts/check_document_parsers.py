"""文档解析自检：验证「按内容嗅探格式」与各格式解析器。

只读，不写数据库、不调嵌入接口，可直连生产数据目录运行。
默认扫描 ``data/uploads/`` 下真实上传的文件，另用临时目录构造各格式样本。

用法：``python -m scripts.check_document_parsers``
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from app.services.document_processor import process_document, sniff_format

failures: list[str] = []


def expect(label: str, actual, want) -> None:
    flag = "PASS" if actual == want else "FAIL"
    if flag == "FAIL":
        failures.append(f"{label}: {actual!r} != {want!r}")
    print(f"{flag} | {label}")


def expect_true(label: str, cond: bool, detail: str = "") -> None:
    flag = "PASS" if cond else "FAIL"
    if not cond:
        failures.append(f"{label}{(' — ' + detail) if detail else ''}")
    print(f"{flag} | {label}")


# ----------------------------- 模块导入 -----------------------------
print("=== 依赖检查 ===")
for mod in ("PyPDF2", "docx", "pptx", "openpyxl", "xlrd"):
    try:
        __import__(mod)
        print(f"PASS | 已安装 {mod}")
    except ImportError as exc:
        failures.append(f"缺少依赖 {mod}：{exc}")
        print(f"FAIL | 缺少依赖 {mod}")


# ----------------------------- 构造样本 -----------------------------
tmp = Path(tempfile.mkdtemp(prefix="yzt_parse_"))

# 假扩展名：内容是 HTML，却叫 .doc —— 正是教务系统导出的那类文件
fake_doc = tmp / "课程标准.doc"
fake_doc.write_bytes(
    ("UTF-8<!doctype html><html><head><meta charset='utf-8'>"
     "<style>body{color:red}</style></head><body>"
     "<h1>《智能体应用开发》课程标准</h1>"
     "<table><tr><th>模块</th><th>学时</th></tr>"
     "<tr><td>智能体基础</td><td>8</td></tr></table>"
     "<script>var x=1;</script></body></html>").encode("utf-8")
)

# GBK 编码的 HTML：教务系统另一种常见导出
gbk_html = tmp / "教学大纲.html"
gbk_html.write_bytes(
    "<html><body><p>一、课程性质与目标</p><p>本课程为专业选修课。</p></body></html>".encode("gb18030")
)

plain = tmp / "说明.txt"
plain.write_text("元·智体 文档解析自检\n第二行中文", encoding="utf-8")

real_doc = tmp / "旧版.doc"
real_doc.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600)

try:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "教学日历"
    ws.append(["周次", "教学内容", "学时"])
    ws.append([1, "课程导论", 2])
    ws.append([2, "智能体基础", 4])
    xlsx = tmp / "教学日历.xlsx"
    wb.save(str(xlsx))
except ImportError:
    xlsx = None

# ----------------------------- 嗅探 -----------------------------
print("\n=== 格式嗅探（按内容，不看扩展名）===")
expect("HTML 伪装成 .doc", sniff_format(fake_doc), "html")
expect("GBK 编码 HTML", sniff_format(gbk_html), "html")
expect("纯文本", sniff_format(plain), "text")
expect("真 OLE2 .doc 识别为 doc", sniff_format(real_doc), "doc")
if xlsx is not None:
    expect("xlsx 识别为 xlsx", sniff_format(xlsx), "xlsx")

# ----------------------------- 解析 -----------------------------
print("\n=== 解析结果 ===")
chunks = process_document(fake_doc)
expect_true("伪装 .doc 能切出切片", len(chunks) > 0, f"chunks={len(chunks)}")
joined = "\n".join(c["text"] for c in chunks)
expect_true("正文标题进入切片", "课程标准" in joined)
expect_true("表格内容进入切片", "智能体基础" in joined and "8" in joined)
expect_true("script/style 已剔除", "var x=1" not in joined and "color:red" not in joined)
expect_true("切片带 doc 名", all(c["doc"] == fake_doc.name for c in chunks))

gbk_chunks = process_document(gbk_html)
gbk_text = "\n".join(c["text"] for c in gbk_chunks)
expect_true("GBK 中文不乱码", "课程性质与目标" in gbk_text, gbk_text[:80])

if xlsx is not None:
    x_chunks = process_document(xlsx)
    x_text = "\n".join(c["text"] for c in x_chunks)
    expect_true("xlsx 切出切片", len(x_chunks) > 0, f"chunks={len(x_chunks)}")
    expect_true("表名作标题块", "【教学日历】" in x_text)
    expect_true("行以竖线拼接", "智能体基础 | 4" in x_text, x_text[:120])
    expect_true("工作表序号作 page", all(c.get("page", 0) >= 1 for c in x_chunks))

print("\n=== 真 OLE2 .doc：应给出可操作提示，而非沉默 ===")
try:
    process_document(real_doc)
    failures.append("真 OLE2 .doc 未报错")
    print("FAIL | 真 OLE2 .doc 未报错")
except Exception as exc:
    msg = str(exc)
    expect_true("提示另存为 .docx", "另存为" in msg and ".docx" in msg, msg)
    expect_true("不再静默 skipped", "不支持的文件类型" not in msg, msg)

# ----------------------------- 真实上传文件 -----------------------------
uploads = Path(__file__).resolve().parents[1] / "data" / "uploads"
print(f"\n=== 真实上传文件（{uploads}）===")
if not uploads.exists():
    print("（目录不存在，跳过）")
else:
    targets = [
        p for p in uploads.iterdir()
        if p.is_file() and p.suffix.lower() in {".doc", ".xls", ".xlsx", ".pdf", ".docx", ".pptx"}
    ]
    if not targets:
        print("（无可解析类型的文件，跳过）")
    for path in sorted(targets):
        try:
            fmt = sniff_format(path)
            got = process_document(path)
            head = "\n".join(c["text"] for c in got)[:60].replace("\n", " ")
            expect_true(f"{path.name} → {fmt}，切片 {len(got)} 条", len(got) > 0, head)
        except Exception as exc:
            failures.append(f"{path.name} 解析失败：{exc}")
            print(f"FAIL | {path.name} 解析失败：{exc}")

print()
if failures:
    print("存在失败项：")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print("全部通过")
