"""Phase 3.1：EDA 环境探测（CLI / daemon / 连接器 / 宿主兼容性 / 修复指引 / 设置与接口）。"""
from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workbench.adapters.eda import EDAAdapter  # noqa: E402
from workbench.api import build_router  # noqa: E402
from workbench.config import AppConfig  # noqa: E402
from workbench.domain import stages as S  # noqa: E402
from workbench.services import eda_env  # noqa: E402
from workbench.services.eda_env import EdaEnvProbe, probe_eda  # noqa: E402
from workbench.services.engine import Workbench  # noqa: E402


def make_wb() -> Workbench:
    tmp = tempfile.mkdtemp(prefix="wb_eda_test_")
    return Workbench(AppConfig(data_dir=Path(tmp) / "data"))


def fake_runner(version=(0, "easyeda-agent v1.28.0\n", ""), health=(0, "{}", "")):
    """可注入的 runner：记录调用，按参数返回预置的 version / health 输出。"""
    calls: list[list[str]] = []

    def run(cmd, timeout):
        calls.append(list(cmd))
        if "--version" in cmd:
            return version
        if "health" in cmd:
            return health
        return 0, "", ""

    run.calls = calls  # type: ignore[attr-defined]
    return run


def health_payload(daemon_ok=True, connector_ok=True, windows=None, host_verdict="ok",
                   vg_verdict="ok", vg_findings=None, rejected_origins=None, project_open=True):
    checks = []
    if not daemon_ok:
        checks.append({"name": "daemon", "status": "fail", "detail": "端口 60832-60841 上没有 easyeda daemon",
                       "fix": "运行 `easyeda daemon start`"})
        return {"status": "not_found", "host": "127.0.0.1", "ports": "60832-60841", "checks": checks}
    checks.append({"name": "daemon", "status": "ok", "detail": "v1.28.0 运行在端口 60832"})
    if connector_ok:
        checks.append({"name": "connector", "status": "ok", "detail": "已连接 1 个窗口"})
        if project_open:
            checks.append({"name": "project", "status": "ok", "detail": "窗口 w1 已打开工程 demo"})
        else:
            checks.append({"name": "project", "status": "warn", "detail": "窗口 w1 没有打开工程",
                           "fix": "在 EasyEDA 里打开要操作的工程"})
    else:
        checks.append({"name": "connector", "status": "fail", "detail": "没有 EasyEDA 窗口连上 daemon",
                       "fix": "在 EasyEDA Pro 导入连接器 .eext，打开工程并开启「允许外部交互」"})
    payload = {
        "status": "found",
        "host": "127.0.0.1",
        "ports": "60832-60841",
        "found": {
            "port": 60832,
            "service": "easyeda-agent",
            "raw": {"pid": 123, "service": "easyeda-agent", "version": "v1.28.0", "status": "ok",
                    "port": 60832, "windows": windows or []},
        },
        "versionGate": {"cli": "v1.28.0", "daemon": "v1.28.0", "verdict": vg_verdict,
                        "findings": vg_findings or []},
        "hostCompatibility": {"baseline": "4.0.0", "recommended": "4.1.60", "verdict": host_verdict},
        "checks": checks,
    }
    if rejected_origins:
        payload["rejectedOrigins"] = rejected_origins
    return payload


class ProbeTests(unittest.TestCase):
    def test_cli_missing(self):
        missing = str(Path(tempfile.mkdtemp(prefix="wb_eda_missing_")) / "no-such-easyeda.exe")
        res = probe_eda(missing, runner=fake_runner())
        self.assertFalse(res["ready"])
        self.assertEqual(res["status"], "not_ready")
        self.assertEqual(res["status_label"], "未就绪")
        self.assertFalse(res["cli"]["found"])
        self.assertIn("未检测到 easyeda CLI", res["summary"])
        self.assertTrue(res["fixes"])
        self.assertIn("easyeda", res["fixes"][0])

    def test_cli_version_failure(self):
        res = probe_eda(sys.executable, runner=fake_runner(version=(1, "", "boom")))
        self.assertFalse(res["ready"])
        self.assertTrue(res["cli"]["found"])
        self.assertIn("无法获取版本", res["summary"])
        self.assertTrue(res["fixes"])

    def test_daemon_not_running(self):
        payload = health_payload(daemon_ok=False)
        runner = fake_runner(health=(1, json.dumps(payload, ensure_ascii=False), ""))
        res = probe_eda(sys.executable, runner=runner)
        self.assertFalse(res["ready"])
        self.assertEqual(res["cli"]["version"], "v1.28.0")
        self.assertFalse(res["daemon"]["running"])
        self.assertIn("daemon 未运行", res["summary"])
        self.assertTrue(any("daemon start" in f for f in res["fixes"]))

    def test_connector_not_connected(self):
        payload = health_payload(connector_ok=False, windows=[])
        runner = fake_runner(health=(0, json.dumps(payload, ensure_ascii=False), ""))
        res = probe_eda(sys.executable, runner=runner)
        self.assertFalse(res["ready"])
        self.assertTrue(res["daemon"]["running"])
        self.assertFalse(res["connector"]["connected"])
        self.assertEqual(res["connector"]["windows"], 0)
        self.assertIn("连接器未连接", res["summary"])
        self.assertTrue(any(".eext" in f for f in res["fixes"]))
        self.assertEqual(len(res["checks"]), 2)

    def test_ready(self):
        windows = [{"windowId": "w1", "connectorVersionOk": True, "context": {"projectName": "demo"}}]
        payload = health_payload(connector_ok=True, windows=windows, host_verdict="ok")
        runner = fake_runner(health=(0, json.dumps(payload, ensure_ascii=False), ""))
        res = probe_eda(sys.executable, runner=runner)
        self.assertTrue(res["ready"])
        self.assertEqual(res["status"], "ready")
        self.assertEqual(res["status_label"], "已就绪")
        self.assertIn("已连接 1 个", res["summary"])
        self.assertEqual(res["daemon"]["version"], "v1.28.0")
        self.assertEqual(res["daemon"]["port"], 60832)
        self.assertEqual(res["connector"]["windows"], 1)
        self.assertEqual(res["host"]["verdict"], "ok")
        self.assertEqual(res["fixes"], [])
        self.assertEqual(res["warnings"], [])
        self.assertTrue(res["project"]["open"])

    def test_stale_connector_warns_not_blocks(self):
        windows = [{"windowId": "w1", "connectorVersionOk": False}]
        findings = [{"component": "connector", "version": "1.21.0", "severity": "block",
                     "reason": "CLI v1.28.0 ≠ connector v1.21.0(差 minor 及以上)",
                     "fix": "重装连接器 .eext"}]
        payload = health_payload(connector_ok=True, windows=windows, vg_verdict="block", vg_findings=findings)
        runner = fake_runner(health=(0, json.dumps(payload, ensure_ascii=False), ""))
        res = probe_eda(sys.executable, runner=runner)
        self.assertTrue(res["ready"])
        self.assertEqual(res["status"], "ready")
        self.assertTrue(res["warnings"])
        self.assertTrue(any("连接器版本" in w and "1.21.0" in w for w in res["warnings"]))
        self.assertEqual(res["fixes"], [])

    def test_stale_connector_window_flag_warns(self):
        windows = [{"windowId": "w1", "connectorVersionOk": False}]
        payload = health_payload(connector_ok=True, windows=windows)
        runner = fake_runner(health=(0, json.dumps(payload, ensure_ascii=False), ""))
        res = probe_eda(sys.executable, runner=runner)
        self.assertTrue(res["ready"])
        self.assertTrue(any("连接器版本" in w for w in res["warnings"]))

    def test_project_not_open_blocks_with_clear_fix(self):
        windows = [{"windowId": "w1", "connectorVersionOk": True}]
        payload = health_payload(connector_ok=True, windows=windows, project_open=False)
        runner = fake_runner(health=(0, json.dumps(payload, ensure_ascii=False), ""))
        res = probe_eda(sys.executable, runner=runner)
        self.assertFalse(res["ready"])
        self.assertIn("没有打开工程", res["summary"])
        self.assertFalse(res["project"]["open"])
        self.assertTrue(any("打开" in f for f in res["fixes"]))

    def test_host_blocked(self):
        windows = [{"windowId": "w1", "connectorVersionOk": True}]
        payload = health_payload(connector_ok=True, windows=windows, host_verdict="block")
        runner = fake_runner(health=(0, json.dumps(payload, ensure_ascii=False), ""))
        res = probe_eda(sys.executable, runner=runner)
        self.assertFalse(res["ready"])
        self.assertIn("宿主版本不兼容", res["summary"])
        self.assertTrue(any("4.1.60" in f for f in res["fixes"]))

    def test_health_invalid_json(self):
        res = probe_eda(sys.executable, runner=fake_runner(health=(0, "not json at all", "")))
        self.assertFalse(res["ready"])
        self.assertIn("有效 JSON", res["daemon"]["error"])
        self.assertTrue(any("easyeda health" in f for f in res["fixes"]))

    def test_daemon_version_mismatch_blocks(self):
        windows = [{"windowId": "w1", "connectorVersionOk": True}]
        findings = [{"component": "daemon", "version": "v1.27.0", "severity": "block",
                     "reason": "daemon v1.27.0 ≠ CLI v1.28.0"}]
        payload = health_payload(connector_ok=True, windows=windows, vg_verdict="block", vg_findings=findings)
        runner = fake_runner(health=(0, json.dumps(payload, ensure_ascii=False), ""))
        res = probe_eda(sys.executable, runner=runner)
        self.assertFalse(res["ready"])
        self.assertIn("版本不一致", res["summary"])
        self.assertTrue(any("daemon stop" in f for f in res["fixes"]))

    def test_rejected_origin_adds_fix(self):
        payload = health_payload(connector_ok=False, windows=[], rejected_origins=["http://evil"])
        runner = fake_runner(health=(0, json.dumps(payload, ensure_ascii=False), ""))
        res = probe_eda(sys.executable, runner=runner)
        self.assertFalse(res["ready"])
        self.assertTrue(any("EASYEDA_CONNECTOR_ORIGINS" in f for f in res["fixes"]))


class ProbeCacheTests(unittest.TestCase):
    def test_cache_and_check_when_not_ready(self):
        payload = health_payload(daemon_ok=False)
        runner = fake_runner(health=(1, json.dumps(payload, ensure_ascii=False), ""))
        probe = EdaEnvProbe(sys.executable, runner=runner, ttl=60)
        first = probe.get()
        self.assertFalse(first["ready"])
        n1 = len(runner.calls)
        probe.get()  # TTL 内走缓存
        self.assertEqual(len(runner.calls), n1)
        probe.check()  # 未就绪时每次都重新探测，避免环境修好后被旧缓存拦住
        self.assertGreater(len(runner.calls), n1)
        n2 = len(runner.calls)
        probe.get(refresh=True)
        self.assertGreater(len(runner.calls), n2)

    def test_check_uses_cache_when_ready(self):
        windows = [{"windowId": "w1", "connectorVersionOk": True}]
        payload = health_payload(connector_ok=True, windows=windows)
        runner = fake_runner(health=(0, json.dumps(payload, ensure_ascii=False), ""))
        probe = EdaEnvProbe(sys.executable, runner=runner, ttl=60)
        self.assertTrue(probe.get()["ready"])
        n1 = len(runner.calls)
        self.assertTrue(probe.check()["ready"])
        self.assertEqual(len(runner.calls), n1)

    def test_refresh_async_populates_snapshot(self):
        payload = health_payload(daemon_ok=False)
        runner = fake_runner(health=(1, json.dumps(payload, ensure_ascii=False), ""))
        probe = EdaEnvProbe(sys.executable, runner=runner, ttl=60)
        probe.refresh_async()
        deadline = time.time() + 2.0
        while probe.snapshot() is None and time.time() < deadline:
            time.sleep(0.02)
        self.assertIsNotNone(probe.snapshot())
        self.assertFalse(probe.snapshot()["ready"])

    def test_probe_never_raises(self):
        def boom(cmd, timeout):
            raise RuntimeError("runner exploded")

        probe = EdaEnvProbe(sys.executable, runner=boom)
        res = probe.get()
        self.assertFalse(res["ready"])
        self.assertIn("环境探测异常", res["summary"])
        self.assertTrue(res["fixes"])


class AdapterAvailabilityTests(unittest.TestCase):
    def test_adapter_reports_not_ready_with_fix(self):
        payload = health_payload(daemon_ok=False)
        runner = fake_runner(health=(1, json.dumps(payload, ensure_ascii=False), ""))
        probe = EdaEnvProbe(sys.executable, runner=runner, ttl=60)
        adapter = EDAAdapter({"name": "EasyEDA 本机适配器"}, sys.executable, probe)
        ok, why = adapter.available()
        self.assertFalse(ok)
        self.assertIn("EDA 环境未就绪", why)
        self.assertIn("修复：", why)
        self.assertIn("daemon start", why)

    def test_adapter_ready(self):
        windows = [{"windowId": "w1", "connectorVersionOk": True}]
        payload = health_payload(connector_ok=True, windows=windows)
        runner = fake_runner(health=(0, json.dumps(payload, ensure_ascii=False), ""))
        probe = EdaEnvProbe(sys.executable, runner=runner, ttl=60)
        adapter = EDAAdapter({"name": "EasyEDA 本机适配器"}, sys.executable, probe)
        self.assertEqual(adapter.available(), (True, ""))


class WorkbenchEnvTests(unittest.TestCase):
    def test_settings_save_and_audit(self):
        wb = make_wb()
        self.assertIn("executable", wb.eda_settings())
        missing = str(Path(tempfile.mkdtemp(prefix="wb_eda_missing_")) / "missing-easyeda.exe")
        env = wb.set_eda_settings({"executable": missing})
        self.assertFalse(env["ready"])
        self.assertEqual(env["executable"], missing)
        self.assertEqual(wb.config.eda_executable, missing)
        row = wb.db.query_one("SELECT * FROM audit_log WHERE action = 'settings:eda' ORDER BY id DESC LIMIT 1")
        self.assertIsNotNone(row)
        # 空值回退默认 easyeda
        env = wb.set_eda_settings({"executable": "  "})
        self.assertEqual(env["executable"], "easyeda")
        with self.assertRaises(ValueError):
            wb.set_eda_settings({"executable": "x" * 600})

    def test_settings_persist_across_restart(self):
        wb = make_wb()
        missing = str(Path(tempfile.mkdtemp(prefix="wb_eda_missing_")) / "missing-easyeda.exe")
        wb.set_eda_settings({"executable": missing})
        wb2 = Workbench(AppConfig(data_dir=wb.config.data_dir))
        self.assertEqual(wb2.config.eda_executable, missing)
        self.assertEqual(wb2.eda_settings()["executable"], missing)

    def test_api_env_endpoint(self):
        wb = make_wb()
        router = build_router(wb)
        missing = str(Path(tempfile.mkdtemp(prefix="wb_eda_missing_")) / "missing-easyeda.exe")
        status, data = router.dispatch("POST", "/api/settings/eda", body={"executable": missing})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertFalse(data["eda"]["ready"])
        self.assertEqual(data["eda"]["executable"], missing)
        status, data = router.dispatch("GET", "/api/env/eda")
        self.assertTrue(data["ok"])
        self.assertFalse(data["eda"]["ready"])
        self.assertIn("fixes", data["eda"])
        status, data = router.dispatch("GET", "/api/settings")
        self.assertEqual(data["eda"]["executable"], missing)

    def test_blocked_eda_task_error_is_clear(self):
        wb = make_wb()
        missing = str(Path(tempfile.mkdtemp(prefix="wb_eda_missing_")) / "missing-easyeda.exe")
        wb.set_eda_settings({"executable": missing})
        team = [t for t in wb.list_teams() if t["name"] == "EDA 设计团队"][0]
        t = wb.submit("做一个电源板", "输入 12V 输出 5V。", team_id=team["id"])
        t = wb.approve(t["id"])
        t = wb.approve(t["id"])
        t = wb.approve(t["id"])
        self.assertEqual(t["status"], S.STATUS_BLOCKED)
        self.assertIn("EDA 环境未就绪", t.get("error") or "")
        self.assertIn("修复：", t.get("error") or "")
        self.assertTrue(any("EDA 环境未就绪" in (s.get("error") or "") for s in wb.subtasks(t["id"])))


if __name__ == "__main__":
    unittest.main()
