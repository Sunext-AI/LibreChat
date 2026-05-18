from pathlib import Path


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".pptx", ".xlsx", ".md", ".txt", ".html", ".htm"}
TEXT_EXTENSIONS = {".md", ".txt", ".html", ".htm"}


class ParsedDocument:
    def __init__(self, text: str, native_document: object | None = None) -> None:
        self.text = text
        self.native_document = native_document


class DocumentParser:
    def is_supported(self, filename: str) -> bool:
        return Path(filename).suffix.lower() in SUPPORTED_EXTENSIONS

    def parse(self, path: Path) -> ParsedDocument:
        if path.suffix.lower() in {".html", ".htm"}:
            return self._parse_html_text(path)
        if path.suffix.lower() in TEXT_EXTENSIONS:
            return ParsedDocument(path.read_text(encoding="utf-8", errors="ignore"))

        try:
            from docling.document_converter import DocumentConverter

            result = DocumentConverter().convert(path)
            document = result.document
            text = document.export_to_markdown()
            return ParsedDocument(text=text, native_document=document)
        except Exception:
            if path.suffix.lower() == ".pdf":
                return self._parse_pdf_text(path)
            if path.suffix.lower() == ".docx":
                return self._parse_docx_text(path)
            if path.suffix.lower() == ".pptx":
                return self._parse_pptx_text(path)
            if path.suffix.lower() == ".xlsx":
                return self._parse_xlsx_text(path)
            raise

    def warmup(self) -> None:
        try:
            from docling.datamodel.base_models import InputFormat
            from docling.document_converter import DocumentConverter

            converter = DocumentConverter()
            converter.initialize_pipeline(InputFormat.PDF)
        except Exception:
            return

    def _parse_pdf_text(self, path: Path) -> ParsedDocument:
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
            return ParsedDocument(text=text)
        except Exception:
            raise

    def _parse_docx_text(self, path: Path) -> ParsedDocument:
        from docx import Document

        document = Document(str(path))
        paragraphs = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
        table_rows = [
            " | ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
            for table in document.tables
            for row in table.rows
        ]
        return ParsedDocument("\n".join(paragraphs + table_rows))

    def _parse_pptx_text(self, path: Path) -> ParsedDocument:
        from pptx import Presentation

        presentation = Presentation(str(path))
        texts: list[str] = []
        for slide in presentation.slides:
            for shape in slide.shapes:
                text = getattr(shape, "text", "")
                if text.strip():
                    texts.append(text.strip())
        return ParsedDocument("\n".join(texts))

    def _parse_xlsx_text(self, path: Path) -> ParsedDocument:
        from openpyxl import load_workbook

        workbook = load_workbook(str(path), data_only=True, read_only=True)
        rows: list[str] = []
        for sheet in workbook.worksheets:
            rows.append(f"# {sheet.title}")
            for row in sheet.iter_rows(values_only=True):
                values = [str(value).strip() for value in row if value is not None and str(value).strip()]
                if values:
                    rows.append(" | ".join(values))
        workbook.close()
        return ParsedDocument("\n".join(rows))

    def _parse_html_text(self, path: Path) -> ParsedDocument:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="ignore"), "html.parser")
        return ParsedDocument(soup.get_text("\n", strip=True))
