from pathlib import Path

from policy_mcp_server.config import Settings
from policy_mcp_server.ingest import (
    PolicyDocument,
    chunk_document,
    department_from_path,
    discover_markdown_paths,
    document_from_path,
    document_type_from_path,
    file_id_for_path,
    metadata_prefix,
    point_id,
    skip_reason,
    split_conversion_markdown,
)


def test_split_conversion_markdown_extracts_metadata_and_content() -> None:
    metadata, title, content = split_conversion_markdown(
        """# 15. CS_IT Policy V4.4.doc

## Conversion metadata

- Source: `test/Quy trình công ty công nghệ/14. IT/1. Quy Che - Chinh Sach/15. CS_IT Policy V4.4.doc`
- Source type: `.doc`
- Status: `converted`
- Converted at: `2026-05-15T23:16:10`

## Content
IT POLICY
"""
    )

    assert title == "15. CS_IT Policy V4.4.doc"
    assert metadata.source_type == ".doc"
    assert metadata.status == "converted"
    assert content == "IT POLICY"


def test_path_metadata_detects_department_and_document_type() -> None:
    source = "test/Quy trình công ty công nghệ/14. IT/1. Quy Che - Chinh Sach/15. CS_IT Policy V4.4.doc"

    assert department_from_path(source) == "14. IT"
    assert document_type_from_path(source, "IT POLICY") == "policy"
    assert document_type_from_path("test/Quy trình công ty công nghệ/7. NhanSu/3. Quy Trinh/QT.doc", "") == "procedure"
    assert document_type_from_path("test/Quy trình công ty công nghệ/9. HanhChinh/4. Huong Dan/HD.doc", "") == "guide"
    assert document_type_from_path("test/Quy trình công ty công nghệ/13. KeToan/2. Quy Dinh/QD.doc", "") == "regulation"
    assert document_type_from_path("test/Quy trình công ty công nghệ/10. BaoHanh/3. Quy Trinh/BieuMau/BM.xlsx", "") == "form"


def test_file_and_point_ids_are_deterministic() -> None:
    path = "test/Quy trình công ty công nghệ/14. IT/1. Quy Che - Chinh Sach/15. CS_IT Policy V4.4.doc.md"

    assert file_id_for_path(path) == file_id_for_path(path)
    assert file_id_for_path(path) != file_id_for_path(path.replace("V4.4", "V4.3"))
    assert point_id(file_id_for_path(path), 2) == point_id(file_id_for_path(path), 2)


def test_chunks_include_metadata_prefix() -> None:
    document = PolicyDocument(
        relative_path="test/Quy trình công ty công nghệ/14. IT/1. Quy Che - Chinh Sach/15. CS_IT Policy V4.4.doc.md",
        title="15. CS_IT Policy V4.4.doc",
        department="14. IT",
        document_type="policy",
        source_type=".doc",
        status="converted",
        version="4.4",
        effective_date="04/12/2019",
        source_path="test/Quy trình công ty công nghệ/14. IT/1. Quy Che - Chinh Sach/15. CS_IT Policy V4.4.doc",
        text="quy định sử dụng vpn email internet " * 30,
    )

    chunks = chunk_document(document, max_words=20)

    assert len(chunks) > 1
    assert chunks[0].text.startswith(metadata_prefix(document))
    assert "Department: 14. IT" in chunks[0].text
    assert "Document type: policy" in chunks[0].text


def test_document_from_path_extracts_best_effort_version_and_effective_date(tmp_path: Path) -> None:
    data_dir = tmp_path / "md"
    doc_path = data_dir / "test/Quy trình công ty công nghệ/14. IT/1. Quy Che - Chinh Sach/15. CS_IT Policy V4.4.doc.md"
    doc_path.parent.mkdir(parents=True)
    doc_path.write_text(
        """# 15. CS_IT Policy V4.4.doc

## Conversion metadata

- Source: `test/Quy trình công ty công nghệ/14. IT/1. Quy Che - Chinh Sach/15. CS_IT Policy V4.4.doc`
- Source type: `.doc`
- Status: `converted`

## Content
Mã tài liệu
IT.CS.01
Phiên bản
4.4
Ngày hiệu lực
04/12/2019
Nội dung quy định sử dụng VPN.
""",
        encoding="utf-8",
    )

    document = document_from_path(doc_path, data_dir)

    assert document.department == "14. IT"
    assert document.document_type == "policy"
    assert document.version == "4.4"
    assert document.effective_date == "04/12/2019"


def test_skip_reason_handles_bad_or_small_documents(tmp_path: Path) -> None:
    path = tmp_path / "doc.md"
    path.write_text("small", encoding="utf-8")
    document = PolicyDocument(
        relative_path="doc.md",
        title="doc",
        department=None,
        document_type="other",
        source_type=".doc",
        status="metadata_only",
        version=None,
        effective_date=None,
        source_path="doc",
        text="small",
    )

    assert skip_reason(path, document, Settings()) == "metadata_only"
    short_doc = document.__class__(**{**document.__dict__, "status": "converted"})
    assert skip_reason(path, short_doc, Settings()) == "text_too_short"


def test_discover_markdown_paths_skips_conversion_reports(tmp_path: Path) -> None:
    (tmp_path / "_conversion_report.md").write_text("report", encoding="utf-8")
    doc = tmp_path / "test/doc.md"
    doc.parent.mkdir()
    doc.write_text("content", encoding="utf-8")

    assert discover_markdown_paths(tmp_path) == [doc]
