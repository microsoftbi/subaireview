"""文档解析：把 docx / md / txt / pdf 解析为统一的结构化章节。

每个章节带：
- no        章节号（如 "03"），用于规则定位
- title     章节标题
- content   章节正文（纯文本）
- anchor    前端渲染用的锚点 id
- char_start 该章节在全文中的字符偏移
"""
import re
from pathlib import Path

SECTION_NO = re.compile(r"^\s*(?:#+\s*)?(?:第\s*)?(\d{1,2})\s*[章\.、\s]\s*(.*)$")

EXPECTED = [
    ("00", "封面与基本信息表"),
    ("01", "游戏基本信息"),
    ("02", "游戏概述与核心玩法"),
    ("03", "世界观、剧情与文案"),
    ("04", "美术与音效"),
    ("05", "数值与商业化"),
    ("06", "未成年人保护与防沉迷"),
    ("07", "技术与运营方案"),
    ("08", "内容自审与合规声明"),
    ("09", "附件清单"),
    ("10", "审读记录"),
]


def _normalize_no(no: str) -> str:
    digits = re.sub(r"\D", "", no or "")
    return digits.zfill(2) if digits else ""


def _split_by_heading(text: str):
    """按「NN 标题」或 markdown 标题切分。"""
    sections = []
    cur_no, cur_title, buf = None, None, []

    def flush():
        nonlocal cur_no, cur_title, buf
        if cur_no is not None:
            sections.append((cur_no, cur_title, "\n".join(buf).strip()))
        elif buf:
            joined = "\n".join(buf).strip()
            if joined:
                sections.append(("", "前言", joined))
        buf = []

    for line in text.splitlines():
        m = SECTION_NO.match(line)
        if m and _is_heading(m, line, cur_no):
            flush()
            cur_no = _normalize_no(m.group(1))
            cur_title = (m.group(2) or "").strip(" #：:")
            buf = []
        else:
            buf.append(line)
    flush()
    return sections


def _is_heading(m, line: str, cur_no) -> bool:
    """排除「01 请示文件、02 出版申请书…」这类正文里的编号列表。

    markdown 标题（带 #）直接视为章节；纯文本行需满足：编号递增、行足够短、不含句号。
    """
    no = int(m.group(1))
    if not (0 <= no <= 10):
        return False
    if line.lstrip().startswith("#"):
        return True
    if cur_no is not None and no <= int(cur_no):
        return False
    title = (m.group(2) or "").strip()
    if not title or len(line) > 40 or "。" in line:
        return False
    return True


def parse_file(path: str, filename: str) -> list:
    suffix = Path(filename).suffix.lower()
    if suffix == ".docx":
        text = _read_docx(path)
    elif suffix == ".pdf":
        text = _read_pdf(path)
    elif suffix in {".md", ".txt", ".markdown"}:
        text = Path(path).read_text(encoding="utf-8", errors="ignore")
    else:
        raise ValueError(f"不支持的文件类型：{suffix}")

    if not text.strip():
        raise ValueError("文档内容为空，无法解析")

    raw = _split_by_heading(text)
    if not raw:
        raw = [("", "全文", text.strip())]

    # 未识别到章节号时，尝试按已知标题匹配
    if all(not r[0] for r in raw):
        raw = _fallback_by_title(text)

    out, cursor = [], 0
    for no, title, content in raw:
        anchor = f"sec-{no}" if no else f"sec-x{len(out)}"
        out.append({
            "no": no,
            "title": title or _title_by_no(no),
            "content": content,
            "anchor": anchor,
            "char_start": cursor,
        })
        cursor += len(content) + 1
    return out


def _title_by_no(no: str) -> str:
    for n, t in EXPECTED:
        if n == no:
            return t
    return "未命名章节"


def _fallback_by_title(text: str):
    """文档没有编号标题时，按已知章节标题定位切分。"""
    positions = []
    for no, title in EXPECTED:
        idx = text.find(title)
        if idx >= 0:
            positions.append((idx, no, title))
    if len(positions) < 2:
        return [("", "全文", text)]
    positions.sort()
    out = []
    for i, (idx, no, title) in enumerate(positions):
        end = positions[i + 1][0] if i + 1 < len(positions) else len(text)
        out.append((no, title, text[idx:end]))
    return out


def _read_docx(path: str) -> str:
    import docx  # python-docx

    doc = docx.Document(path)
    lines = []
    for p in doc.paragraphs:
        txt = p.text.rstrip()
        if not txt:
            continue
        style = (p.style.name or "").lower()
        if style.startswith("heading") or style.startswith("标题"):
            lines.append(f"## {txt}")
        else:
            lines.append(txt)

    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip().replace("\n", " ") for c in row.cells]
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def _read_pdf(path: str) -> str:
    try:
        import fitz  # PyMuPDF，可选依赖
    except ImportError as exc:
        raise ValueError("PDF 解析需要安装 PyMuPDF：pip install pymupdf") from exc

    doc = fitz.open(path)
    pages = []
    for page in doc:
        pages.append(page.get_text("text"))
    return "\n".join(pages)
