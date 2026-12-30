from pathlib import Path
import importlib
import json
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

SAMPLE_PCB = """(version 20171130)
(net 0 "")
(net 1 "A")
(net 2 "B")
(gr_line (start 0 0) (end 20 0) (layer Edge.Cuts) (width 0.05))
(gr_line (start 20 0) (end 20 20) (layer Edge.Cuts) (width 0.05))
(gr_line (start 20 20) (end 0 20) (layer Edge.Cuts) (width 0.05))
(gr_line (start 0 20) (end 0 0) (layer Edge.Cuts) (width 0.05))
(module R1 (layer F.Cu) (at 5 5 90)
 (fp_text reference R1 (at 0 0) (layer F.SilkS))
 (pad 1 smd rect (at -1 0 90) (size 1 1) (layers F.Cu) (net 1 A))
 (pad 2 smd rect (at 1 0 90) (size 1 1) (layers F.Cu) (net 2 B)))
(module R2 (layer F.Cu) (at 5 5)
 (fp_text reference R2 (at 0 0) (layer F.SilkS))
 (pad 1 smd rect (at -1 0) (size 1 1) (layers F.Cu) (net 1 A))
 (pad 2 smd rect (at 1 0) (size 1 1) (layers F.Cu) (net 2 B)))
"""


class PcbLayoutToolTests(unittest.TestCase):
    def setUp(self):
        self.pcb_layout = importlib.import_module("pcb_layout")
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.pcb = self.root / "sample.kicad_pcb"
        self.pcb.write_text(SAMPLE_PCB, encoding="utf-8")

    def tearDown(self):
        self.folder.cleanup()

    def analyze(self, text=None):
        if text is not None:
            self.pcb.write_text(text, encoding="utf-8")
        return self.pcb_layout.analyze_layout(self.pcb)

    def test_parser_handles_nested_lists_and_quoted_strings(self):
        self.assertEqual(self.pcb_layout.parse_sexpr('(net 1 "A B")'), [["net", "1", "A B"]])

    def test_modern_footprint_keyword_is_supported(self):
        report = self.analyze(SAMPLE_PCB.replace("(module ", "(footprint "))
        self.assertEqual(report["counts"]["modules"], 2)

    def test_module_and_pad_rotations_are_cumulative(self):
        layout = self.pcb_layout.parse_pcb(self.pcb)
        pad = next(module for module in layout["modules"] if module["ref"] == "R1")["pads"][0]
        self.assertAlmostEqual(pad["x"], 6.0)
        self.assertAlmostEqual(pad["y"], 5.0)

    def test_overlapping_pads_are_reported(self):
        violations = self.analyze()["violations"]
        pairs = {frozenset((item.get("a"), item.get("b"))) for item in violations if item["kind"] == "pad_overlap"}
        self.assertIn(frozenset(("R1.1", "R2.2")), pairs)

    def test_multi_pad_net_without_tracks_is_unconnected(self):
        nets = {item["net"] for item in self.analyze()["violations"] if item["kind"] == "unconnected_net"}
        self.assertEqual(nets, {"A", "B"})

    def test_track_between_pads_connects_the_net(self):
        text = SAMPLE_PCB.replace(
            "(module R2",
            "(segment (start 6 5) (end 4 5) (width 0.25) (layer F.Cu) (net 1 A))\n(module R2",
        )
        nets = {item["net"] for item in self.analyze(text)["violations"] if item["kind"] == "unconnected_net"}
        self.assertNotIn("A", nets)

    def test_circular_npth_with_one_size_value_is_supported(self):
        text = SAMPLE_PCB.replace(
            "(module R2",
            '(module H1 (layer F.Cu) (at 10 10)\n'
            ' (fp_text reference H1 (at 0 0) (layer F.SilkS))\n'
            ' (pad "" np_thru_hole circle (at 0 0) (size 3.2) (drill 3.2) (layers "*.Cu" "*.Mask")))\n'
            "(module R2",
        )
        hole_path = self.root / "hole.kicad_pcb"
        hole_path.write_text(text, encoding="utf-8")
        layout = self.pcb_layout.parse_pcb(hole_path)
        hole = next(module for module in layout["modules"] if module["ref"] == "H1")["pads"][0]
        self.assertTrue(hole["npth"])
        self.assertEqual(hole["width"], 3.2)

    def test_via_to_other_net_pad_clearance_is_reported(self):
        text = SAMPLE_PCB.replace(
            "(module R1",
            "(via (at 6.6 5) (size 0.6) (drill 0.3) (layers F.Cu B.Cu) (net 1 A))\n(module R1",
        )
        self.assertTrue(any(item["kind"] == "via_pad_clearance" for item in self.analyze(text)["violations"]))

    def test_track_to_mounting_hole_clearance_is_reported(self):
        text = SAMPLE_PCB.replace(
            "(module R1",
            "(segment (start 8 10) (end 12 10) (width 0.25) (layer F.Cu) (net 2 B))\n"
            "(module H1 (layer F.Cu) (at 10 10)\n"
            ' (fp_text reference H1 (at 0 0) (layer F.SilkS))\n'
            ' (pad "" np_thru_hole circle (at 0 0) (size 3.2) (drill 3.2) (layers "*.Cu" "*.Mask")))\n'
            "(module R1",
        )
        self.assertTrue(any(item["kind"] == "track_hole_clearance" for item in self.analyze(text)["violations"]))

    def test_json_report_round_trip(self):
        report = self.analyze()
        self.assertEqual(json.loads(json.dumps(report, ensure_ascii=False))["counts"]["modules"], 2)


class DeliveryPackageToolTests(unittest.TestCase):
    def setUp(self):
        self.package_delivery = importlib.import_module("package_delivery")
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.source = self.root / "source"
        self.source.mkdir()
        (self.source / "说明.txt").write_text(" Touch Air 工作流交付\n", encoding="utf-8")
        (self.source / "data").mkdir()
        (self.source / "data" / "网络表.csv").write_text("网络,引脚\nA,1\n", encoding="utf-8")
        (self.source / "__pycache__").mkdir()
        (self.source / "__pycache__" / "x.pyc").write_bytes(b"cache")
        (self.source / ".env").write_text("SECRET=do-not-package\n", encoding="utf-8")

    def tearDown(self):
        self.folder.cleanup()

    def build(self):
        output = self.root / "交付包.zip"
        checklist = self.root / "交付校验.txt"
        summary = self.package_delivery.build_package(self.source, output, checklist, root_name="demo")
        return output, checklist, summary

    def test_package_contains_unicode_files_and_excludes_local_state(self):
        output, _, _ = self.build()
        with zipfile.ZipFile(output) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(
                set(archive.namelist()),
                {"demo/说明.txt", "demo/data/网络表.csv"},
            )

    def test_checklist_records_counts_sizes_and_sha256(self):
        output, checklist, summary = self.build()
        text = checklist.read_text(encoding="utf-8")
        self.assertIn("文件数：2", text)
        self.assertIn(summary["sha256"], text)
        self.assertIn("CRC 校验：通过", text)
        self.assertIn("说明.txt", text)

    def test_package_can_be_independently_verified(self):
        output, _, summary = self.build()
        verified = self.package_delivery.verify_package(output, expected_sha256=summary["sha256"])
        self.assertEqual(verified["file_count"], 2)
        self.assertEqual(verified["sha256"], summary["sha256"])

    def test_corrupt_archive_is_rejected(self):
        output, _, summary = self.build()
        output.write_bytes(output.read_bytes()[:-8] + b"broken!!")
        with self.assertRaises(ValueError):
            self.package_delivery.verify_package(output, expected_sha256=summary["sha256"])

    def test_output_inside_source_is_not_recursively_packaged(self):
        output = self.source / "nested" / "package.zip"
        output.parent.mkdir()
        checklist = self.source / "nested" / "checklist.txt"
        self.package_delivery.build_package(self.source, output, checklist, root_name="demo")
        with zipfile.ZipFile(output) as archive:
            self.assertFalse(any("package.zip" in name or "checklist.txt" in name for name in archive.namelist()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
