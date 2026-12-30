from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile


SKILL_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL_ROOT / "scripts"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_module(name: str):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def run_script(name: str, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, str(SCRIPTS / f"{name}.py"), *args],
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=60,
    )


def parse_stdout(proc: subprocess.CompletedProcess) -> dict:
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise AssertionError(f"stdout is not JSON: {proc.stdout!r}; stderr={proc.stderr!r}") from exc


class ContractValidationTests(unittest.TestCase):
    def test_new_contracts_and_scripts_pass_validator(self):
        module = load_module("validate_eda_contract")
        expected = {
            "audit-silkscreen-geometry": "audit_silkscreen_geometry",
            "normalize-native-drc": "normalize_native_drc",
            "audit-native-bom": "audit_native_bom",
            "audit-export-text": "audit_export_text",
            "audit-delivery-bundle": "audit_delivery_bundle",
        }
        for name, script in expected.items():
            with self.subTest(name=name):
                contract_path = SCRIPTS / f"{script}.contract.json"
                contract = json.loads(contract_path.read_text(encoding="utf-8"))
                errors = module.validate_contract(contract)
                self.assertEqual(errors, [])
                self.assertEqual(contract["name"], name)
                self.assertTrue((SCRIPTS / f"{script}.py").is_file())


class SilkscreenGeometryTests(unittest.TestCase):
    def setUp(self):
        self.module = load_module("audit_silkscreen_geometry")
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.pcb = self.root / "pcb.json"
        self.silk = self.root / "silk.json"
        self.pcb.write_text(json.dumps({
            "components": [{
                "designator": "R1",
                "primitiveId": "c1",
                "pads": [{"padNumber": "1", "layer": 1, "x": 100, "y": 100, "width": 20, "height": 40, "rotation": 90}],
            }],
            "outline": {"points": [[0, 0], [1000, 0], [1000, 1000], [0, 1000]]},
        }), encoding="utf-8")
        self.write_silk(gap=6.0)

    def tearDown(self):
        self.temp.cleanup()

    def write_silk(self, gap: float, text: str = "\ufffd"):
        # Rotated pad AABB is x=80..120, y=90..110; text sits above with requested gap.
        self.silk.write_text(json.dumps({
            "result": {"texts": [{
                "kind": "attribute", "key": "Designator", "text": text, "layer": 3,
                "componentId": "c1", "valueVisible": True, "visible": True,
                "bbox": {"minX": 90, "minY": 110 + gap, "maxX": 110, "maxY": 130 + gap},
            }]}
        }), encoding="utf-8")

    def test_rotated_pad_swaps_width_and_height(self):
        box = self.module.pad_bbox({"x": 100, "y": 100, "width": 20, "height": 40, "rotation": 90})
        self.assertEqual(box, (80.0, 90.0, 120.0, 110.0))

    def test_success_between_hard_and_planning_threshold_passes_by_default(self):
        proc = run_script("audit_silkscreen_geometry", ["--pcb-dump", str(self.pcb), "--silk", str(self.silk)])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        data = parse_stdout(proc)
        self.assertEqual(data["status"], "pass")
        self.assertEqual(data["counts"]["pairsBelowHard"], 0)
        self.assertEqual(data["counts"]["pairsBelowTarget"], 1)
        self.assertAlmostEqual(data["minSilkPadGapMil"], 6.0, places=3)

    def test_planning_target_fail_flag_and_hard_failure(self):
        proc = run_script("audit_silkscreen_geometry", ["--pcb-dump", str(self.pcb), "--silk", str(self.silk), "--fail-on-target"])
        self.assertEqual(proc.returncode, 2)
        self.write_silk(gap=0.5)
        proc = run_script("audit_silkscreen_geometry", ["--pcb-dump", str(self.pcb), "--silk", str(self.silk)])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(parse_stdout(proc)["counts"]["pairsBelowHard"], 1)

    def test_invalid_input_hash_mismatch_path_escape_and_overwrite(self):
        bad = self.root / "bad.json"
        bad.write_text("not json", encoding="utf-8")
        self.assertEqual(run_script("audit_silkscreen_geometry", ["--pcb-dump", str(bad), "--silk", str(self.silk)]).returncode, 2)
        self.assertEqual(run_script("audit_silkscreen_geometry", [
            "--pcb-dump", str(self.pcb), "--silk", str(self.silk), "--expect-source-sha256", "0" * 64,
        ]).returncode, 2)
        outside = self.root.parent / "outside_silk.json"
        self.assertEqual(run_script("audit_silkscreen_geometry", [
            "--root", str(self.root), "--pcb-dump", "pcb.json", "--silk", "../outside_silk.json",
        ]).returncode, 2)
        output = self.root / "report.json"
        output.write_text("{}", encoding="utf-8")
        self.assertEqual(run_script("audit_silkscreen_geometry", [
            "--pcb-dump", str(self.pcb), "--silk", str(self.silk), "--output", str(output),
        ]).returncode, 2)


class NativeDrcTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write(self, name: str, text: str) -> Path:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_pass_and_log_prefix_nested_failure(self):
        passed = self.write("pass.json", "log prefix\n" + json.dumps({"result": {"passed": True, "total": 0, "violations": []}}) + "\ntrailer")
        proc = run_script("normalize_native_drc", [str(passed)])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        data = parse_stdout(proc)
        self.assertEqual(data["status"], "pass")

        nested = self.write("nested.json", "noise\n" + json.dumps({
            "result": {
                "passed": False, "total": 1, "counts": {},
                "violations": [],
                "nativeResult": {"violations": [{"errorObjType": "Track", "explanation": {
                    "message": "disconnected", "errData": {"position": {"x": 100, "y": 200}, "obj1": "e1", "obj1Type": "Track"}
                }}]},
            }
        }))
        proc = run_script("normalize_native_drc", [str(nested)])
        self.assertEqual(proc.returncode, 2)
        data = parse_stdout(proc)
        self.assertEqual(data["status"], "fail")
        self.assertEqual(data["violationCount"], 1)
        self.assertEqual(data["firstViolations"][0]["xMil"], 10.0)
        self.assertEqual(data["source"], "nativeResult.violations")

    def test_tool_error_is_not_pass(self):
        error = self.write("error.json", json.dumps({"result": {"passed": True, "total": 0, "violations": [], "message": "INTERNAL_ERROR: Check pin API did not return an array"}}))
        proc = run_script("normalize_native_drc", [str(error)])
        self.assertEqual(proc.returncode, 2)
        data = parse_stdout(proc)
        self.assertEqual(data["status"], "error")
        self.assertTrue(data["toolErrors"])

    def test_invalid_input_hash_mismatch_path_escape_and_overwrite(self):
        bad = self.write("bad.json", "not json")
        self.assertEqual(run_script("normalize_native_drc", [str(bad)]).returncode, 2)
        good = self.write("good.json", json.dumps({"result": {"passed": True, "total": 0, "violations": []}}))
        self.assertEqual(run_script("normalize_native_drc", [str(good), "--expect-source-sha256", "0" * 64]).returncode, 2)
        (self.root / "outside.json").write_text("{}", encoding="utf-8")
        self.assertEqual(run_script("normalize_native_drc", ["--root", str(self.root), "--output", "../escape.json", str(good)]).returncode, 2)
        output = self.root / "report.json"
        output.write_text("{}", encoding="utf-8")
        self.assertEqual(run_script("normalize_native_drc", [str(good), "--output", str(output)]).returncode, 2)


class NativeBomTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def write_bom(self, rows: list[list[str]], name: str = "bom.csv") -> Path:
        header = "No.\tQuantity\tComment\tDesignator\tFootprint\tValue\tManufacturer Part\tManufacturer\tSupplier Part\tSupplier"
        lines = [header] + ["\t".join(row) for row in rows]
        path = self.root / name
        path.write_text("\n".join(lines) + "\n", encoding="utf-16")
        return path

    def write_pcb(self, components: list[tuple[str, str]]) -> Path:
        path = self.root / "pcb.json"
        path.write_text(json.dumps({"components": [{"designator": d, "device": m} for d, m in components]}), encoding="utf-8")
        return path

    def test_success_with_pcb_cross_check(self):
        bom = self.write_bom([
            ["1", "2", "10k", "R1,R2", "R0603", "10k", "MPN-R", "Maker", "C100", "LCSC"],
            ["2", "1", "1uF", "C1", "C0603", "1uF", "MPN-C", "Maker", "C200", "LCSC"],
        ])
        pcb = self.write_pcb([("R1", "MPN-R"), ("R2", "MPN-R"), ("C1", "MPN-C")])
        proc = run_script("audit_native_bom", [str(bom), "--pcb-dump", str(pcb), "--expect-component-count", "3"])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        data = parse_stdout(proc)
        self.assertEqual(data["rowCount"], 2)
        self.assertEqual(data["componentCount"], 3)
        self.assertEqual(data["uniqueSupplierPartCount"], 2)
        self.assertEqual(data["encoding"], "utf-16")
        self.assertEqual(data["pcbCrossCheck"]["mpnMismatchCount"], 0)

    def test_duplicate_missing_supplier_and_mpn_mismatch_fail(self):
        bom = self.write_bom([
            ["1", "1", "10k", "R1", "R0603", "10k", "MPN-R", "Maker", "C100", "LCSC"],
            ["2", "1", "10k", "R1", "R0603", "10k", "MPN-R", "Maker", "", "LCSC"],
        ])
        proc = run_script("audit_native_bom", [str(bom)])
        self.assertEqual(proc.returncode, 2)
        data = parse_stdout(proc)
        self.assertEqual(data["duplicateDesignatorCount"], 1)
        self.assertEqual(data["missingSupplierPartCount"], 1)

        ok_bom = self.write_bom([["1", "1", "10k", "R1", "R0603", "10k", "MPN-R", "Maker", "C100", "LCSC"]], "ok.csv")
        pcb = self.write_pcb([("R1", "DIFFERENT-MPN")])
        proc = run_script("audit_native_bom", [str(ok_bom), "--pcb-dump", str(pcb)])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(parse_stdout(proc)["pcbCrossCheck"]["mpnMismatchCount"], 1)

    def test_invalid_input_hash_mismatch_path_escape_and_overwrite(self):
        bad = self.root / "bad.csv"
        bad.write_text("Foo\tBar\n1\t2\n", encoding="utf-8")
        self.assertEqual(run_script("audit_native_bom", [str(bad)]).returncode, 2)
        bom = self.write_bom([["1", "1", "10k", "R1", "R0603", "10k", "MPN-R", "Maker", "C100", "LCSC"]])
        self.assertEqual(run_script("audit_native_bom", [str(bom), "--expect-source-sha256", "0" * 64]).returncode, 2)
        self.assertEqual(run_script("audit_native_bom", ["--root", str(self.root), "--output", "../escape.json", str(bom)]).returncode, 2)
        output = self.root / "report.json"
        output.write_text("{}", encoding="utf-8")
        self.assertEqual(run_script("audit_native_bom", [str(bom), "--output", str(output)]).returncode, 2)


class ExportTextTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.text = self.root / "text.json"
        self.expect = self.root / "expect.json"

    def tearDown(self):
        self.temp.cleanup()

    def test_success_missing_title_garbling_and_forbidden(self):
        self.text.write_text(json.dumps({"01.pdf": "原理图 电源/旁路 嘉立创EDA"}, ensure_ascii=False), encoding="utf-8")
        self.expect.write_text(json.dumps({"01.pdf": ["电源", "原理图"]}, ensure_ascii=False), encoding="utf-8")
        proc = run_script("audit_export_text", ["--text-json", str(self.text), "--expect-map", str(self.expect)])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(parse_stdout(proc)["status"], "pass")

        self.expect.write_text(json.dumps({"01.pdf": ["电源", "不存在的标题"]}, ensure_ascii=False), encoding="utf-8")
        proc = run_script("audit_export_text", ["--text-json", str(self.text), "--expect-map", str(self.expect)])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(parse_stdout(proc)["files"][0]["missingExpectations"], ["不存在的标题"])

        self.text.write_text(json.dumps({"01.pdf": "原理图 电源 \ufffd"}, ensure_ascii=False), encoding="utf-8")
        proc = run_script("audit_export_text", ["--text-json", str(self.text)])
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(parse_stdout(proc)["files"][0]["replacementChars"], 1)

        forbid = self.root / "forbid.json"
        forbid.write_text(json.dumps({"*.pdf": ["µç"]}, ensure_ascii=False), encoding="utf-8")
        bad_text = self.root / "bad_text.json"
        bad_text.write_text(json.dumps({"01.pdf": "µçԴ 原理图"}, ensure_ascii=False), encoding="utf-8")
        proc = run_script("audit_export_text", ["--text-json", str(bad_text), "--forbid-map", str(forbid)])
        self.assertEqual(proc.returncode, 2)

    def test_invalid_input_hash_mismatch_path_escape_and_overwrite(self):
        self.text.write_text(json.dumps({"a.pdf": "原理图"}, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(run_script("audit_export_text", ["--text-json", str(self.text), "--expect-source-sha256", "0" * 64]).returncode, 2)
        self.assertEqual(run_script("audit_export_text", ["--root", str(self.root), "--text-json", "text.json", "--output", "../escape.json"]).returncode, 2)
        output = self.root / "report.json"
        output.write_text("{}", encoding="utf-8")
        self.assertEqual(run_script("audit_export_text", ["--text-json", str(self.text), "--output", str(output)]).returncode, 2)
        bad = self.root / "bad.json"
        bad.write_text("{}", encoding="utf-8")
        self.assertEqual(run_script("audit_export_text", ["--text-json", str(bad)]).returncode, 2)
        missing = self.root / "missing_expect.json"
        missing.write_text(json.dumps({"missing.pdf": ["x"]}), encoding="utf-8")
        self.assertEqual(run_script("audit_export_text", ["--text-json", str(self.text), "--expect-map", str(missing)]).returncode, 2)


class DeliveryBundleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "delivery"
        (self.source / "pdf").mkdir(parents=True)
        self.files = {
            "说明.txt": "交付说明\n".encode("utf-8"),
            "pdf/01.pdf": b"%PDF-fake-bytes",
        }
        for name, payload in self.files.items():
            (self.source / name).write_bytes(payload)
        manifest = "".join(f"{sha256_bytes(payload)}  {name}\n" for name, payload in sorted(self.files.items()))
        (self.source / "SHA256SUMS.txt").write_text(manifest, encoding="utf-8", newline="\n")
        self.manifest_bytes = (self.source / "SHA256SUMS.txt").read_bytes()
        self.archive = self.root / "release.zip"
        self.build_zip("package/")

    def tearDown(self):
        self.temp.cleanup()

    def build_zip(self, prefix: str, extra: dict[str, bytes] | None = None):
        if self.archive.exists():
            self.archive.unlink()
        with zipfile.ZipFile(self.archive, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, payload in self.files.items():
                archive.writestr(prefix + name, payload)
            archive.writestr(prefix + "SHA256SUMS.txt", self.manifest_bytes)
            for name, payload in (extra or {}).items():
                archive.writestr(name, payload)

    def test_success_with_copy_and_release_manifest(self):
        copy = self.root / "copy.zip"
        copy.write_bytes(self.archive.read_bytes())
        manifest = self.root / "release.json"
        manifest.write_text(json.dumps({
            "releaseZip": {
                "file": "release.zip", "bytes": self.archive.stat().st_size,
                "sha256": sha256_bytes(self.archive.read_bytes()), "zipEntries": 3,
                "innerManifestLines": 2, "innerManifestVerified": 2, "innerManifestAllOk": True,
                "entries": ["package/说明.txt", "package/pdf/01.pdf", "package/SHA256SUMS.txt"],
            },
            "checks": {"innerManifestAllOk": True, "crcOk": True},
        }, ensure_ascii=False), encoding="utf-8")
        proc = run_script("audit_delivery_bundle", [
            "--source", str(self.source), "--archive", str(self.archive), "--copy", str(copy),
            "--release-manifest", str(manifest), "--expect-archive-sha256", sha256_bytes(self.archive.read_bytes()),
        ])
        self.assertEqual(proc.returncode, 0, proc.stdout)
        data = parse_stdout(proc)
        self.assertEqual(data["status"], "pass")
        self.assertEqual(data["archive"]["zipEntryCount"], 3)
        self.assertEqual(data["archive"]["innerManifestVerified"], 2)
        self.assertTrue(data["copy"]["ok"])

    def test_hash_mismatch_unlisted_and_copy_mismatch(self):
        wrong = self.root / "wrong.json"
        wrong.write_text(json.dumps({"a": 1}), encoding="utf-8")
        self.assertEqual(run_script("audit_delivery_bundle", [
            "--source", str(self.source), "--archive", str(self.archive), "--expect-archive-sha256", "0" * 64,
        ]).returncode, 2)
        (self.source / "extra.txt").write_text("unlisted", encoding="utf-8")
        proc = run_script("audit_delivery_bundle", ["--source", str(self.source)])
        self.assertEqual(proc.returncode, 2)
        self.assertIn("extra.txt", parse_stdout(proc)["source"]["unlistedFiles"])
        (self.source / "extra.txt").unlink()
        (self.source / "说明.txt").write_bytes(b"tampered")
        self.assertEqual(run_script("audit_delivery_bundle", ["--source", str(self.source)]).returncode, 2)
        (self.source / "说明.txt").write_bytes(self.files["说明.txt"])
        copy = self.root / "copy.zip"
        copy.write_bytes(b"different")
        self.assertEqual(run_script("audit_delivery_bundle", [
            "--source", str(self.source), "--archive", str(self.archive), "--copy", str(copy),
        ]).returncode, 2)
        self.assertTrue(wrong.exists())

    def test_path_escape_zip_and_output_root(self):
        self.build_zip("package/", extra={"../evil.txt": b"bad"})
        proc = run_script("audit_delivery_bundle", ["--source", str(self.source), "--archive", str(self.archive)])
        self.assertEqual(proc.returncode, 2)
        self.assertTrue(any("unsafe ZIP member" in error for error in parse_stdout(proc)["errors"]))
        self.build_zip("package/")
        (self.root / "outside.json").write_text("{}", encoding="utf-8")
        proc = run_script("audit_delivery_bundle", [
            "--root", str(self.root), "--source", "delivery", "--archive", "release.zip", "--output", "../escape.json",
        ])
        self.assertEqual(proc.returncode, 2)

    def test_invalid_input_and_overwrite_refusal(self):
        missing = self.root / "missing.zip"
        self.assertEqual(run_script("audit_delivery_bundle", [
            "--source", str(self.source), "--archive", str(missing),
        ]).returncode, 2)
        output = self.root / "report.json"
        output.write_text("{}", encoding="utf-8")
        self.assertEqual(run_script("audit_delivery_bundle", [
            "--source", str(self.source), "--archive", str(self.archive), "--output", str(output),
        ]).returncode, 2)
        bad_source = self.root / "bad_delivery"
        bad_source.mkdir()
        (bad_source / "SHA256SUMS.txt").write_text("../escape  x\n", encoding="utf-8")
        self.assertEqual(run_script("audit_delivery_bundle", ["--source", str(bad_source)]).returncode, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
