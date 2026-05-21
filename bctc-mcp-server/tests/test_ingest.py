from bctc_mcp_server.ingest import (
    ReportDocument,
    chunk_report,
    file_id_for_path,
    is_selected_ocr_path,
    metadata_prefix,
    point_id,
    report_name_from_path,
)


def test_filters_selected_ocr_paths() -> None:
    assert is_selected_ocr_path(
        "ocr_results/FPT/2024/FPT_Baocaotaichinh_2024_Kiemtoan_Hopnhat/file_extracted.txt",
        ("FPT",),
        (2024,),
    )
    assert not is_selected_ocr_path(
        "ocr_results/FPT/2021/FPT_Baocaotaichinh_2021_Kiemtoan_Hopnhat/file_extracted.txt",
        ("FPT",),
        (2024,),
    )
    assert not is_selected_ocr_path(
        "ocr_results/AAA/2024/AAA_Baocaotaichinh_2024_Kiemtoan_Hopnhat/file_extracted.txt",
        ("FPT",),
        (2024,),
    )


def test_file_and_point_ids_are_deterministic() -> None:
    path = "ocr_results/FPT/2024/report/report_extracted.txt"
    assert file_id_for_path(path) == file_id_for_path(path)
    assert file_id_for_path(path) != file_id_for_path(path.replace("2024", "2023"))
    assert point_id(file_id_for_path(path), 2) == point_id(file_id_for_path(path), 2)


def test_chunks_include_metadata_prefix() -> None:
    report = ReportDocument(
        ticker="FPT",
        year=2024,
        report_name="FPT_Baocaotaichinh_2024_Kiemtoan_Hopnhat",
        source_path="ocr_results/FPT/2024/report/report_extracted.txt",
        text="doanh thu loi nhuan " * 30,
    )

    chunks = chunk_report(report, max_tokens=20)

    assert len(chunks) > 1
    assert chunks[0].text.startswith(metadata_prefix(report))
    assert "Ticker: FPT" in chunks[0].text
    assert "Year: 2024" in chunks[0].text


def test_report_name_uses_parent_directory() -> None:
    assert (
        report_name_from_path("ocr_results/FPT/2024/FPT_Bao_cao/FPT_Bao_cao_extracted.txt")
        == "FPT_Bao_cao"
    )
