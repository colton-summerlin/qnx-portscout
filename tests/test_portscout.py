import json, re, subprocess, sys, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from portscout import scan as S, rules as R

EX = ROOT / "examples" / "sensor-loop"

def names(rep, sev):
    return {f["name"] for f in rep["findings"] if f["severity"] == sev}

class T(unittest.TestCase):
    def test_linux_loop_blockers(self):
        rep = S.scan(EX / "linux-only") if (EX / "linux-only").exists() else None
        rep = S.scan_source(EX / "sensor_loop_linux.c", "sensor_loop_linux.c")[0]
        got = {f["name"] for f in rep if f["severity"] == "block"}
        for n in ["epoll_create1", "epoll_ctl", "epoll_wait", "timerfd_create", "timerfd_settime", "eventfd",
                  "sched_setaffinity", "prctl", "sys/epoll.h", "sys/eventfd.h", "sys/timerfd.h", "sys/prctl.h"]:
            self.assertIn(n, got)

    def test_qnx_loop_clean(self):
        f, used, _ = S.scan_source(EX / "sensor_loop_qnx.c", "sensor_loop_qnx.c")
        self.assertEqual([x for x in f if x["severity"] in ("block", "warn", "verify")], [])
        for n in ["ChannelCreate", "ConnectAttach", "MsgReceivePulse", "timer_create", "ThreadCtl", "pthread_setname_np"]:
            self.assertIn(n, used)

    def test_guards_comments_strings_members(self):
        f, _, _ = S.scan_source(ROOT / "tests/fixtures/guarded.c", "guarded.c")
        sev = {x["name"]: x["severity"] for x in f}
        self.assertEqual(sev.get("epoll_create1"), "guarded")
        self.assertEqual(sev.get("sys/epoll.h"), "guarded")
        self.assertNotIn("epoll_wait", sev)       # comment
        self.assertNotIn("timerfd_create", sev)   # string
        self.assertNotIn("eventfd", sev)          # struct member call

    def test_rule_doc_links_are_real_qnx80_pages(self):
        pages = set(S.INDEX.values())
        for name, r in R.SYMBOLS.items():
            for u in r["docs"]:
                self.assertTrue(u.replace(R.DOC, "") in pages, f"{name}: {u}")

    def test_flagged_symbols_really_absent_from_qnx80_index(self):
        for name in R.SYMBOLS:
            self.assertNotIn(name, S.INDEX, f"{name} is documented in QNX 8.0, rule is wrong")

    def test_kit_and_cli(self):
        out = ROOT / "tests" / "_kit"
        r = subprocess.run([sys.executable, "-m", "portscout", "kit", str(EX), "--out", str(out)], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        tc = (out / "qnx-aarch64le.cmake").read_text()
        self.assertIn("gcc_ntoaarch64le", tc); self.assertIn("CMAKE_SYSTEM_NAME QNX", tc)
        self.assertTrue((out / "TODO.md").read_text().count("- [ ]") >= 8)
        r = subprocess.run([sys.executable, "-m", "portscout", "scan", str(EX), "--fail-on", "block", "--no-color"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        import shutil; shutil.rmtree(out)

    def test_verify_dry_run_with_host_gcc(self):
        rep = S.scan(EX)
        res = S.verify(rep, cc=["gcc"])
        self.assertTrue(res["epoll_wait"])  # host is Linux: the probe mechanism works (on QNX this is False)

if __name__ == "__main__":
    unittest.main(verbosity=2)
