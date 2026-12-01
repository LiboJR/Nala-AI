"""
E.D.I.T.H. — File Intelligence System (Module 9)

Reads and extracts text/structured content from the formats listed in the
spec: PDF, DOCX, XLSX, CSV, TXT, JSON, PNG/JPG (image metadata only here —
actual visual analysis lives in vision_module.py).
"""

import csv
import json
from pathlib import Path


def read_txt(path: str) -> str:
    return Path(path).read_text(encoding="utf-8", errors="replace")


def read_json(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def read_csv(path: str, max_rows: int = 500) -> list:
    rows = []
    with open(path, newline="", encoding="utf-8", errors="replace") as f:
        reader = csv.reader(f)
        for i, row in enumerate(reader):
            if i >= max_rows:
                break
            rows.append(row)
    return rows


def read_pdf(path: str) -> str:
    try:
        from pypdf import PdfReader
    except ImportError:
        raise RuntimeError("pip install pypdf")
    reader = PdfReader(path)
    return "\n".join((page.extract_text() or "") for page in reader.pages)


def read_docx(path: str) -> str:
    try:
        import docx
    except ImportError:
        raise RuntimeError("pip install python-docx")
    doc = docx.Document(path)
    return "\n".join(p.text for p in doc.paragraphs)


def read_xlsx(path: str, max_rows: int = 500) -> dict:
    try:
        from openpyxl import load_workbook
    except ImportError:
        raise RuntimeError("pip install openpyxl")
    wb = load_workbook(path, read_only=True, data_only=True)
    sheets = {}
    for name in wb.sheetnames:
        ws = wb[name]
        rows = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= max_rows:
                break
            rows.append(row)
        sheets[name] = rows
    return sheets


EXTENSION_HANDLERS = {
    ".txt": read_txt,
    ".json": read_json,
    ".csv": read_csv,
    ".pdf": read_pdf,
    ".docx": read_docx,
    ".xlsx": read_xlsx,
}


def read_file(path: str):
    """Dispatch to the right reader based on extension. Returns the
    extracted content (type varies: str for txt/pdf/docx, dict/list for
    json/csv/xlsx)."""
    ext = Path(path).suffix.lower()
    handler = EXTENSION_HANDLERS.get(ext)
    if not handler:
        raise ValueError(f"Unsupported file type: {ext}")
    return handler(path)


def summarize_for_prompt(path: str, max_chars: int = 4000) -> str:
    """Produce a text blob suitable for handing to an LLM as context —
    truncated so a single file doesn't blow the context window."""
    content = read_file(path)
    if isinstance(content, str):
        text = content
    else:
        text = json.dumps(content, default=str, indent=2)
    if len(text) > max_chars:
        text = text[:max_chars] + f"\n...[truncated, {len(text)} chars total]"
    return text


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        print(summarize_for_prompt(sys.argv[1]))
    else:
        print("Usage: python file_intel.py <path>")
