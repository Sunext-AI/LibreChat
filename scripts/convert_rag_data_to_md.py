#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import re
import tempfile
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable

EXTRA_DEPS = Path("/tmp/rag-md-deps")
if EXTRA_DEPS.exists():
    sys.path.insert(0, str(EXTRA_DEPS))

from docx import Document
from openpyxl import load_workbook
from pypdf import PdfReader

try:
    import xlrd
except Exception:  # pragma: no cover - optional dependency
    xlrd = None

try:
    from pptx import Presentation
except Exception:  # pragma: no cover - optional dependency
    Presentation = None

try:
    import fitz
except Exception:  # pragma: no cover - optional dependency
    fitz = None


SUPPORTED = {
    ".doc",
    ".docx",
    ".dotx",
    ".pdf",
    ".txt",
    ".xls",
    ".xlsx",
    ".xlt",
    ".xltx",
    ".pptx",
}

METADATA_ONLY = {".mpp", ".ppt", ".wmv"}
OFFICE_WORD = {".docx", ".dotx"}
OFFICE_EXCEL_XML = {".xlsx", ".xltx"}
OFFICE_EXCEL_OLD = {".xls", ".xlt"}
WORD_XML_FILES = (
    "word/document.xml",
    "word/header1.xml",
    "word/header2.xml",
    "word/header3.xml",
    "word/footer1.xml",
    "word/footer2.xml",
    "word/footer3.xml",
    "word/footnotes.xml",
    "word/endnotes.xml",
)
WORD_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}


def slug_status(message: str) -> str:
    return re.sub(r"\s+", " ", message).strip()


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    compact: list[str] = []
    blank_count = 0
    for line in lines:
        if line.strip():
            blank_count = 0
            compact.append(line)
            continue
        blank_count += 1
        if blank_count <= 2:
            compact.append("")
    return "\n".join(compact).strip()


def markdown_escape_cell(value: object) -> str:
    if value is None:
        return ""
    text = str(value).replace("\n", "<br>").replace("\r", "")
    return text.replace("|", r"\|").strip()


def table_to_markdown(rows: Iterable[Iterable[object]]) -> str:
    cleaned = [[markdown_escape_cell(cell) for cell in row] for row in rows]
    cleaned = [row for row in cleaned if any(cell for cell in row)]
    if not cleaned:
        return ""

    width = max(len(row) for row in cleaned)
    padded = [row + [""] * (width - len(row)) for row in cleaned]
    header = padded[0]
    separator = ["---"] * width
    body = padded[1:]
    markdown_rows = [header, separator, *body]
    return "\n".join("| " + " | ".join(row) + " |" for row in markdown_rows)


def paragraph_text(paragraph: ET.Element) -> str:
    parts: list[str] = []
    for node in paragraph.iter():
        if node.tag == f"{{{WORD_NS['w']}}}t" and node.text:
            parts.append(node.text)
        elif node.tag == f"{{{WORD_NS['w']}}}tab":
            parts.append("\t")
        elif node.tag == f"{{{WORD_NS['w']}}}br":
            parts.append("\n")
    return normalize_text("".join(parts))


def ooxml_word_to_markdown(path: Path) -> str:
    blocks: list[str] = []
    with zipfile.ZipFile(path) as archive:
        for xml_name in WORD_XML_FILES:
            if xml_name not in archive.namelist():
                continue
            root = ET.fromstring(archive.read(xml_name))
            paragraphs = [
                paragraph_text(paragraph)
                for paragraph in root.findall(".//w:p", WORD_NS)
            ]
            paragraphs = [paragraph for paragraph in paragraphs if paragraph]
            if paragraphs:
                label = xml_name.removeprefix("word/").removesuffix(".xml")
                blocks.append(f"## {label}\n\n" + "\n\n".join(paragraphs))
    return "\n\n".join(blocks)


def docx_to_markdown(path: Path) -> str:
    try:
        doc = Document(path)
    except Exception:
        return ooxml_word_to_markdown(path)

    blocks: list[str] = []
    for paragraph in doc.paragraphs:
        text = normalize_text(paragraph.text)
        if text:
            blocks.append(text)

    for index, table in enumerate(doc.tables, start=1):
        rows = [[cell.text for cell in row.cells] for row in table.rows]
        rendered = table_to_markdown(rows)
        if rendered:
            blocks.append(f"## Table {index}\n\n{rendered}")

    rendered = "\n\n".join(blocks)
    if rendered:
        return rendered
    return ooxml_word_to_markdown(path)


def tesseract_lang_args() -> list[str]:
    tmp_tessdata = Path("/tmp/tessdata")
    if (tmp_tessdata / "vie.traineddata").exists():
        return ["--tessdata-dir", str(tmp_tessdata), "-l", "vie+eng"]
    return ["-l", "eng"]


def ocr_pdf_to_markdown(path: Path) -> str:
    if fitz is None:
        return ""

    document = fitz.open(str(path))
    blocks: list[str] = []
    lang_args = tesseract_lang_args()
    with tempfile.TemporaryDirectory(prefix="rag-pdf-ocr-") as tmpdir:
        tmp_path = Path(tmpdir)
        for page_index in range(document.page_count):
            page = document.load_page(page_index)
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
            image_path = tmp_path / f"page-{page_index + 1}.png"
            pixmap.save(str(image_path))
            result = subprocess.run(
                ["tesseract", str(image_path), "stdout", *lang_args],
                check=False,
                capture_output=True,
                text=True,
                timeout=180,
            )
            text = normalize_text(result.stdout)
            if text:
                blocks.append(f"## Page {page_index + 1} OCR\n\n{text}")
    document.close()
    return "\n\n".join(blocks)


def doc_to_markdown(path: Path) -> str:
    result = subprocess.run(
        ["textutil", "-convert", "txt", "-stdout", str(path)],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return normalize_text(result.stdout)


def pdf_to_markdown(path: Path) -> str:
    reader = PdfReader(str(path))
    blocks: list[str] = []
    for page_index, page in enumerate(reader.pages, start=1):
        text = normalize_text(page.extract_text() or "")
        if text:
            blocks.append(f"## Page {page_index}\n\n{text}")
    rendered = "\n\n".join(blocks)
    if rendered:
        return rendered
    return ocr_pdf_to_markdown(path)


def txt_to_markdown(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "cp1258", "latin-1"):
        try:
            return normalize_text(data.decode(encoding))
        except UnicodeDecodeError:
            continue
    return normalize_text(data.decode("utf-8", errors="replace"))


def excel_xml_to_markdown(path: Path) -> str:
    workbook = load_workbook(path, data_only=True, read_only=True)
    blocks: list[str] = []
    for sheet in workbook.worksheets:
        rows = list(sheet.iter_rows(values_only=True))
        rendered = table_to_markdown(rows)
        if rendered:
            blocks.append(f"## Sheet: {sheet.title}\n\n{rendered}")
    workbook.close()
    return "\n\n".join(blocks)


def excel_old_to_markdown(path: Path) -> str:
    if xlrd is None:
        raise RuntimeError("xlrd is not installed")

    workbook = xlrd.open_workbook(str(path), on_demand=True)
    blocks: list[str] = []
    for sheet_name in workbook.sheet_names():
        sheet = workbook.sheet_by_name(sheet_name)
        rows = [sheet.row_values(row_index) for row_index in range(sheet.nrows)]
        rendered = table_to_markdown(rows)
        if rendered:
            blocks.append(f"## Sheet: {sheet.name}\n\n{rendered}")
    workbook.release_resources()
    return "\n\n".join(blocks)


def pptx_to_markdown(path: Path) -> str:
    if Presentation is None:
        raise RuntimeError("python-pptx is not installed")

    presentation = Presentation(str(path))
    slides: list[str] = []
    for slide_index, slide in enumerate(presentation.slides, start=1):
        parts: list[str] = []
        for shape in slide.shapes:
            if hasattr(shape, "text") and normalize_text(shape.text):
                parts.append(normalize_text(shape.text))
            if getattr(shape, "has_table", False):
                rows = [[cell.text for cell in row.cells] for row in shape.table.rows]
                rendered = table_to_markdown(rows)
                if rendered:
                    parts.append(rendered)
        if parts:
            slides.append(f"## Slide {slide_index}\n\n" + "\n\n".join(parts))
    return "\n\n".join(slides)


def metadata_only_markdown(path: Path, reason: str) -> str:
    stat = path.stat()
    size = stat.st_size
    modified = dt.datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")
    return "\n".join(
        [
            f"Không trích xuất nội dung tự động: {reason}.",
            "",
            "## File metadata",
            "",
            f"- Original file: `{path.name}`",
            f"- Size: {size} bytes",
            f"- Modified: {modified}",
        ],
    )


def convert_content(path: Path) -> tuple[str, str]:
    suffix = path.suffix.lower()
    if suffix in OFFICE_WORD:
        return docx_to_markdown(path), "converted"
    if suffix == ".doc":
        return doc_to_markdown(path), "converted"
    if suffix == ".pdf":
        return pdf_to_markdown(path), "converted"
    if suffix == ".txt":
        return txt_to_markdown(path), "converted"
    if suffix in OFFICE_EXCEL_XML:
        return excel_xml_to_markdown(path), "converted"
    if suffix in OFFICE_EXCEL_OLD:
        return excel_old_to_markdown(path), "converted"
    if suffix == ".pptx":
        return pptx_to_markdown(path), "converted"
    if suffix in METADATA_ONLY:
        reason = "định dạng nhị phân không có parser nội dung trong môi trường hiện tại"
        return metadata_only_markdown(path, reason), "metadata_only"
    raise RuntimeError(f"unsupported extension: {suffix or '<none>'}")


def make_header(source_root: Path, path: Path, status: str) -> str:
    relative = path.relative_to(source_root)
    suffix = path.suffix.lower() or "unknown"
    converted_at = dt.datetime.now().isoformat(timespec="seconds")
    return "\n".join(
        [
            f"# {path.name}",
            "",
            "## Conversion metadata",
            "",
            f"- Source: `{relative}`",
            f"- Source type: `{suffix}`",
            f"- Status: `{status}`",
            f"- Converted at: `{converted_at}`",
            "",
            "## Content",
            "",
        ],
    )


def output_path_for(source_root: Path, output_root: Path, path: Path) -> Path:
    relative = path.relative_to(source_root)
    return output_root / relative.parent / f"{relative.name}.md"


def iter_source_files(source_root: Path, output_root: Path) -> list[Path]:
    output_root_resolved = output_root.resolve()
    files: list[Path] = []
    for path in source_root.rglob("*"):
        if not path.is_file():
            continue
        try:
            if output_root_resolved in path.resolve().parents:
                continue
        except FileNotFoundError:
            pass
        files.append(path)
    return sorted(files, key=lambda item: str(item).lower())


def write_markdown(output_path: Path, content: str) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")


def convert_all(source_root: Path, output_root: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    files = iter_source_files(source_root, output_root)
    for index, path in enumerate(files, start=1):
        relative = str(path.relative_to(source_root))
        out_path = output_path_for(source_root, output_root, path)
        suffix = path.suffix.lower()

        try:
            body, status = convert_content(path)
            body = normalize_text(body)
            if not body:
                status = "empty_or_unextractable"
                body = metadata_only_markdown(path, "không tìm thấy text có thể trích xuất")
            content = make_header(source_root, path, status) + body + "\n"
            write_markdown(out_path, content)
            rows.append(
                {
                    "source": relative,
                    "output": str(out_path.relative_to(output_root)),
                    "extension": suffix,
                    "status": status,
                    "message": "",
                },
            )
        except Exception as exc:
            message = slug_status(str(exc))
            status = "failed"
            if suffix not in SUPPORTED and suffix not in METADATA_ONLY:
                status = "unsupported"
            content = make_header(source_root, path, status)
            content += metadata_only_markdown(path, message or "không hỗ trợ") + "\n"
            write_markdown(out_path, content)
            rows.append(
                {
                    "source": relative,
                    "output": str(out_path.relative_to(output_root)),
                    "extension": suffix,
                    "status": status,
                    "message": message,
                },
            )

        if index % 50 == 0:
            print(f"Converted {index}/{len(files)} files...", flush=True)

    return rows


def write_report(output_root: Path, rows: list[dict[str, str]]) -> None:
    report_path = output_root / "_conversion_report.csv"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    with report_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["source", "output", "extension", "status", "message"],
        )
        writer.writeheader()
        writer.writerows(rows)

    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1

    summary = ["# Conversion report", "", "## Status counts", ""]
    for status, count in sorted(counts.items()):
        summary.append(f"- {status}: {count}")
    summary.extend(["", "## Failed or metadata-only files", ""])
    notable = [row for row in rows if row["status"] != "converted"]
    if not notable:
        summary.append("All files converted.")
    for row in notable:
        safe_source = html.escape(row["source"])
        safe_message = html.escape(row["message"])
        summary.append(f"- `{safe_source}`: {row['status']} {safe_message}".rstrip())
    (output_root / "_conversion_report.md").write_text("\n".join(summary) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", default="rag-data-test")
    parser.add_argument("--output", default="rag-data-test/md")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    source_root = Path(args.source).resolve()
    output_root = Path(args.output).resolve()
    if not source_root.exists():
        print(f"Source directory not found: {source_root}", file=sys.stderr)
        return 1

    rows = convert_all(source_root, output_root)
    write_report(output_root, rows)
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    print(f"Done. Files: {len(rows)}. Status: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
