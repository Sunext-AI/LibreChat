import unittest

from ingest_hf_financial_rag import (
    Chunk,
    ReportDocument,
    build_mongo_file_record,
    build_qdrant_points,
    chunk_report,
    file_id_for_path,
    is_selected_ocr_path,
    metadata_prefix,
    point_id,
    report_name_from_path,
)


class FinancialRagIngestTests(unittest.TestCase):
    def test_filters_selected_ocr_paths(self) -> None:
        self.assertTrue(
            is_selected_ocr_path(
                "ocr_results/FPT/2024/FPT_Baocaotaichinh_2024_Kiemtoan_Hopnhat/file_extracted.txt",
                ("FPT",),
                (2024,),
            )
        )
        self.assertFalse(
            is_selected_ocr_path(
                "ocr_results/FPT/2021/FPT_Baocaotaichinh_2021_Kiemtoan_Hopnhat/file_extracted.txt",
                ("FPT",),
                (2024,),
            )
        )
        self.assertFalse(
            is_selected_ocr_path(
                "ocr_results/AAA/2024/AAA_Baocaotaichinh_2024_Kiemtoan_Hopnhat/file_extracted.txt",
                ("FPT",),
                (2024,),
            )
        )

    def test_file_and_point_ids_are_deterministic(self) -> None:
        path = "ocr_results/FPT/2024/report/report_extracted.txt"
        self.assertEqual(file_id_for_path(path), file_id_for_path(path))
        self.assertNotEqual(file_id_for_path(path), file_id_for_path(path.replace("2024", "2023")))
        self.assertEqual(point_id(file_id_for_path(path), 2), point_id(file_id_for_path(path), 2))

    def test_chunks_include_metadata_prefix(self) -> None:
        report = ReportDocument(
            ticker="FPT",
            year=2024,
            report_name="FPT_Baocaotaichinh_2024_Kiemtoan_Hopnhat",
            source_path="ocr_results/FPT/2024/report/report_extracted.txt",
            text="doanh thu loi nhuan " * 30,
        )

        chunks = chunk_report(report, max_tokens=20)

        self.assertGreater(len(chunks), 1)
        self.assertTrue(chunks[0].text.startswith(metadata_prefix(report)))
        self.assertIn("Ticker: FPT", chunks[0].text)
        self.assertIn("Year: 2024", chunks[0].text)

    def test_report_name_uses_parent_directory(self) -> None:
        self.assertEqual(
            report_name_from_path("ocr_results/FPT/2024/FPT_Bao_cao/FPT_Bao_cao_extracted.txt"),
            "FPT_Bao_cao",
        )

    def test_qdrant_points_and_mongo_file_record_shape(self) -> None:
        report = ReportDocument(
            ticker="VCB",
            year=2023,
            report_name="VCB_Baocaotaichinh_2023_Kiemtoan_Hopnhat",
            source_path="ocr_results/VCB/2023/report/report_extracted.txt",
            text="noi dung bao cao",
        )
        chunks = [Chunk(index=0, text="Ticker: VCB\nnoi dung")]
        points = build_qdrant_points(
            report=report,
            chunks=chunks,
            vectors=[[0.1, 0.2, 0.3]],
            agent_id="agent_test",
            user_id="user_test",
        )
        record = build_mongo_file_record(report, user_id="user_test", tenant_id="tenant_test")

        self.assertEqual(points[0]["payload"]["entity_id"], "agent_test")
        self.assertEqual(points[0]["payload"]["ticker"], "VCB")
        self.assertEqual(points[0]["payload"]["year"], 2023)
        self.assertEqual(record["file_id"], report.file_id)
        self.assertEqual(record["filepath"], "vectordb")
        self.assertEqual(record["context"], "agents")
        self.assertTrue(record["embedded"])


if __name__ == "__main__":
    unittest.main()
