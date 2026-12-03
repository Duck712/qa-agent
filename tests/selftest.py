#!/usr/bin/env python3
"""selftest.py — cài qa-agent vào một dự án nháp và kiểm từng mảnh. Chạy sau mỗi lần sửa kit/ hoặc install.py.

    python3 tests/selftest.py          # vài giây
    python3 tests/selftest.py --keep   # giữ thư mục nháp để soi
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OK, BAD = 0, 0


def check(cond: bool, msg: str, detail: str = "") -> None:
    global OK, BAD
    if cond:
        OK += 1
        print(f"  ✓ {msg}")
    else:
        BAD += 1
        print(f"  ✗ {msg}" + (f"\n      {detail[:600]}" if detail else ""))


def run(args: list[str], cwd: Path, env: dict | None = None, stdin: str | None = None) -> subprocess.CompletedProcess:
    e = dict(os.environ)
    e.pop("CLAUDE_PROJECT_DIR", None)
    if env:
        e.update(env)
    return subprocess.run(args, cwd=cwd, env=e, input=stdin, text=True, capture_output=True)


def hook(proj: Path, script: str, tool: str, ti: dict, cwd: Path | None = None, agent: str = "") -> int:
    payload = {"tool_name": tool, "tool_input": ti, **({"agent_id": "a1", "agent_type": agent} if agent else {})}
    r = run([sys.executable, str(proj / ".claude/qa-scripts" / script)], cwd or proj,
            {"CLAUDE_PROJECT_DIR": str(proj)}, json.dumps(payload))
    return r.returncode


def qa(proj: Path, *args: str) -> subprocess.CompletedProcess:
    return run([sys.executable, ".claude/qa-scripts/qa_check.py", *args], proj, {"CLAUDE_PROJECT_DIR": str(proj)})


DUP_MIN = 25    # từ — đoạn lặp nguyên văn dài hơn ở 2 file kit là chép luật, nên viết một chỗ rồi trỏ tới
DUP_OK = ("câu hỏi để thử",   # đầu mỗi checklist: tester mở thẳng file checklist, phải thấy luật ngay tại đó
          "playwright/mcp")   # khai server MCP riêng của từng agent


def dup_passages() -> list[str]:
    import difflib
    import itertools
    kit = REPO / "kit" / ".claude"
    files = sorted(p for d in ("skills", "commands", "agents") for p in (kit / d).rglob("*.md"))
    words = {}
    for p in files:
        t = p.read_text(encoding="utf-8")
        words[p] = (t, [(m.group(0).lower(), m.start(), m.end()) for m in re.finditer(r"\w+", t)])
    out = []
    for a, b in itertools.combinations(files, 2):
        (ta, wa), (_, wb) = words[a], words[b]
        sm = difflib.SequenceMatcher(None, [w for w, _, _ in wa], [w for w, _, _ in wb], autojunk=False)
        for m in sm.get_matching_blocks():
            if m.size >= DUP_MIN:
                s = ta[wa[m.a][1]:wa[m.a + m.size - 1][2]]
                if not any(k in s for k in DUP_OK):
                    out.append(f"{m.size} từ: {a.relative_to(kit)} ↔ {b.relative_to(kit)}: {s[:120]!r}")
    return out


def main() -> int:
    keep = "--keep" in sys.argv
    tmp = Path(tempfile.mkdtemp(prefix="qa-agent-selftest-"))
    proj = tmp / "san-pham"
    (proj / ".claude").mkdir(parents=True)
    (proj / "src").mkdir()
    (proj / "src" / "app.js").write_text("console.log(1)\n")
    (proj / ".claude" / "settings.json").write_text(json.dumps({
        "permissions": {"allow": ["Bash(npm test:*)"]},
        "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo dev-hook"}]}]},
    }))
    (proj / ".mcp.json").write_text(json.dumps({"mcpServers": {"db": {"command": "db-mcp"}}}))

    print("[1] cài lần đầu")
    r = run([sys.executable, str(REPO / "install.py"), str(proj), "--name", "Sản phẩm thử"], tmp)
    check(r.returncode == 0, "install.py chạy xong", r.stderr + r.stdout)
    for p in ["qa/QA.md", "qa/SCOPE.md", "qa/LESSONS.md", "qa/testcases/_TEMPLATE.md", ".claude/agents/qa-tester.md",
              ".claude/commands/qa.md", ".claude/skills/qa/SKILL.md", ".claude/skills/qa-targets/ai.md",
              ".claude/qa-scripts/qa_check.py", ".claude/qa-agent.json", "qa/evidence/_inbox"]:
        check((proj / p).exists(), f"có {p}")
    check("Sản phẩm thử" in (proj / "qa/QA.md").read_text(), "thay tên sản phẩm vào QA.md")
    leftovers = [str(p) for p in (proj / ".claude").rglob("*.md") if "{{" in p.read_text()]
    check(not leftovers, "không còn placeholder {{…}} trong .claude/", ", ".join(leftovers))
    if os.name == "nt":
        qc = (proj / ".claude/qa-scripts/qa_check.py").read_text(encoding="utf-8")
        check("python3 " not in qc and qc.startswith("#!/usr/bin/env python3\n"),
              "Windows: hướng dẫn trong script dùng `python` (python3 là lối tắt Store), shebang giữ nguyên")
    st = json.loads((proj / ".claude/settings.json").read_text())
    check("Bash(npm test:*)" in st["permissions"]["allow"] and "mcp__browser" in st["permissions"]["allow"],
          "settings.json: giữ quyền cũ + thêm quyền qa")
    cmds = json.dumps(st["hooks"])
    check("dev-hook" in cmds and "guard_evidence.py" in cmds and "guard_readonly.py" in cmds,
          "settings.json: giữ hook cũ + thêm 2 hook qa")
    mcp = json.loads((proj / ".mcp.json").read_text())
    args = mcp["mcpServers"]["browser"]["args"]
    od = args[args.index("--output-dir") + 1]
    check("db" in mcp["mcpServers"], ".mcp.json: giữ server cũ của dự án")
    check(Path(od).is_absolute() and od.startswith((proj.resolve() / "qa/evidence/_inbox").as_posix()),
          ".mcp.json: --output-dir tuyệt đối trong qa/evidence/_inbox", od)
    check(not any("@latest" in a for a in args), ".mcp.json: version MCP khoá cứng, không @latest")
    agent = (proj / ".claude/agents/qa-tester.md").read_text()
    check((proj.resolve() / "qa/evidence/_inbox/tester").as_posix() in agent and "@latest" not in agent,
          "qa-tester: output-dir tuyệt đối + version khoá")

    print("\n[2] cài lại / cập nhật")
    r = run([sys.executable, str(REPO / "install.py"), str(proj)], tmp)
    check(r.returncode == 1, "cài lại không có --update → từ chối")
    (proj / "qa/QA.md").write_text((proj / "qa/QA.md").read_text() + "\n<!-- dữ liệu của QA -->\n")
    edited = proj / ".claude/skills/qa-knowledge/bug-patterns.md"
    edited.write_text(edited.read_text() + "\n99. dòng dự án tự thêm\n")
    r = run([sys.executable, str(REPO / "install.py"), str(proj), "--update"], tmp)
    check(r.returncode == 0, "--update chạy xong", r.stderr + r.stdout)
    check("dữ liệu của QA" in (proj / "qa/QA.md").read_text(), "--update không ghi đè dữ liệu qa/")
    check("dòng dự án tự thêm" in edited.read_text() and "đã sửa tay" in r.stdout,
          "--update giữ file người dùng đã sửa tay và báo ra", r.stdout)
    qa_new = (proj / "qa/QA.md").read_text()
    (proj / "qa/QA.md").write_text("\n".join(l for l in qa_new.splitlines() if "Hồ sơ quy trình" not in l) + "\n")
    (proj / "qa/an-toan.json").unlink()
    r = run([sys.executable, str(REPO / "install.py"), str(proj), "--update"], tmp)
    check(r.returncode == 0 and "chưa có dòng `- Hồ sơ quy trình:`" in (r.stdout or "") and (proj / "qa/an-toan.json").is_file(),
          "--update dự án cũ: tạo an-toan.json, nhắc QA.md thiếu dòng mới", (r.stdout or "") + (r.stderr or ""))
    rb = subprocess.run([sys.executable, "-I", str(REPO / "install.py"), str(proj), "--update"], cwd=tmp, capture_output=True)
    check(rb.returncode == 0 and b"Traceback" not in rb.stderr,
          "install.py chạy `python -I` (console không phải UTF-8) không crash vì chữ có dấu", rb.stderr.decode("utf-8", "replace")[-300:])
    (proj / "qa/QA.md").write_text(qa_new)
    st2 = json.loads((proj / ".claude/settings.json").read_text())
    n_hooks = sum(1 for e in st2["hooks"]["PreToolUse"] for h in e["hooks"] if "guard_" in json.dumps(h))
    check(n_hooks == 2, "--update không nhân đôi hook", str(n_hooks))

    print("\n[3] guard_evidence")
    ev = proj / "qa/evidence/r1/TC-A-001/01.png"
    check(hook(proj, "guard_evidence.py", "mcp__browser__browser_take_screenshot", {"filename": "/tmp/x.png"}) == 2,
          "chặn screenshot ra /tmp")
    check(hook(proj, "guard_evidence.py", "mcp__browser__browser_take_screenshot", {}) == 0,
          "cho screenshot không khai filename (dùng output-dir)")
    check(hook(proj, "guard_evidence.py", "mcp__browser__browser_take_screenshot", {"filename": str(ev)}) == 0,
          "cho đường dẫn tuyệt đối trong qa/evidence/")
    check(hook(proj, "guard_evidence.py", "mcp__browser__browser_take_screenshot", {"filename": "../../x.png"}) == 2,
          "chặn đường dẫn tương đối có ..")
    check(hook(proj, "guard_evidence.py", "mcp__mobile__mobile_start_screen_recording", {}) == 2,
          "chặn quay màn hình không khai output")
    check(hook(proj, "guard_evidence.py", "Bash", {"command": "cp qa/evidence/a.png ~/Desktop/a.png"}) == 2,
          "chặn Bash chép ảnh ra ngoài")
    check(hook(proj, "guard_evidence.py", "Bash", {"command": "mv qa/evidence/_inbox/tester/a.png qa/evidence/r1/TC-A-001/"}) == 0,
          "cho Bash chuyển ảnh trong qa/evidence")

    print("\n[4] guard_readonly")
    qa_md = proj / "qa/QA.md"
    qa_md.write_text(qa_md.read_text().replace("- Chỉ đọc: ", "- Chỉ đọc: src"))
    check(hook(proj, "guard_readonly.py", "Edit", {"file_path": str(proj / "src/app.js")}) == 2, "chặn Edit vào src/")
    check(hook(proj, "guard_readonly.py", "Write", {"file_path": str(proj / "qa/testcases/a.md")}) == 0, "cho ghi qa/")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "echo x >> src/app.js"}) == 2, "chặn Bash append vào src/")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "sed -i '' s/1/2/ src/app.js"}) == 2, "chặn sed -i vào src/")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "cp src/app.js qa/sandbox/"}) == 0, "cho cp LẤY từ src/")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "cat src/app.js | grep log"}) == 0, "cho đọc thuần")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "cd src && rm app.js"}) == 2, "chặn cd src && rm")
    ro = lambda tool, cmd, agent="qa-evidence-check": hook(proj, "guard_readonly.py", tool, {"command": cmd}, agent=agent)
    check(ro("Bash", "echo PASS >> qa/runs/r1/RUNLOG.md") == 2 and
          ro("PowerShell", "Set-Content -LiteralPath qa/runs/r1/RUNLOG.md -Value x", "qa-source-check") == 2,
          "agent soi chỉ đọc: chặn ghi vào qa/ (Bash và PowerShell)")
    check(ro("PowerShell", "Get-FileHash qa/evidence/r1/a.png 2>$null") == 0 and ro("Bash", "ls qa 2>nul") == 0
          and ro("Bash", "python .claude/qa-scripts/qa_check.py run r1") == 0, "agent soi chỉ đọc: đọc/băm/chạy qa_check vẫn được")
    bom = run([sys.executable, str(proj / ".claude/qa-scripts/guard_readonly.py")], proj, {"CLAUDE_PROJECT_DIR": str(proj)},
              "﻿" + json.dumps({"tool_name": "Bash", "tool_input": {"command": "echo x >> src/app.js"}}))
    check(bom.returncode == 2, "payload có BOM (PowerShell 5.1 pipe) vẫn đọc được, không lọt qua", bom.stderr)
    scratch = (Path(tempfile.gettempdir()) / "qa-soi-nhap.txt").as_posix()
    check(ro("Bash", f"echo x > {scratch}") == 0, "agent soi chỉ đọc: ghi ra thư mục tạm ngoài dự án vẫn được")
    check(ro("Bash", "echo x > qa/evidence/r1/TC-A-001/note.txt", "qa-tester") == 0 and
          ro("Bash", "echo x > qa/evidence/r1/TC-A-001/note.txt", "") == 0, "tester và phiên chính vẫn ghi qa/ bình thường")

    print("\n[5] qa_check tc")
    scope = proj / "qa/SCOPE.md"
    scope.write_text(scope.read_text().replace("| | | | | |\n\n## 3.", "| REQ-DK-1 | Đăng ký | web | R1 | chức năng |\n\n## 3.", 1))
    tcf = proj / "qa/testcases/dang-ky.md"
    tc1 = """## TC-DK-001 — Đăng ký bằng email hợp lệ
- REQ: REQ-DK-1
- Target: web
- Loại: chức năng
- Kiểu: normal
- Mức: R1
- Nguồn: REQ-DK-1
- Tag: smoke
- Regression: có
- Bước:
  1. Mở trang đăng ký, nhập QA-x@example.test
  2. Bấm Đăng ký
- Kỳ vọng:
  1. Ô email nhận giá trị
  2. Hiện "Kiểm tra hộp thư", tài khoản ở trạng thái chờ kích hoạt
- Bằng chứng cần: ảnh bước 2 + Page URL
"""
    tcf.write_text("# TC — Đăng ký\n\n" + tc1)
    r = qa(proj, "tc")
    check(r.returncode == 1 and "REQ-DK-1: thiếu TC `Kiểu: abnormal`" in r.stdout, "bắt REQ thiếu ca abnormal", r.stdout)
    tc2 = tc1.replace("TC-DK-001 — Đăng ký bằng email hợp lệ", "TC-DK-002 — Email sai định dạng bị từ chối") \
             .replace("Kiểu: normal", "Kiểu: abnormal").replace("- Tag: smoke\n", "") \
             .replace('Hiện "Kiểm tra hộp thư", tài khoản ở trạng thái chờ kích hoạt', "Hệ thống hoạt động đúng")
    tcf.write_text(tcf.read_text() + "\n" + tc2)
    r = qa(proj, "tc")
    check(r.returncode == 1 and "kỳ vọng có từ mơ hồ" in r.stdout, "bắt kỳ vọng mơ hồ", r.stdout)
    tcf.write_text(tcf.read_text().replace("Hệ thống hoạt động đúng", 'Hiện lỗi "Email không hợp lệ", không tạo tài khoản'))
    r = qa(proj, "tc")
    check(r.returncode == 0 and "bộ TC sạch" in r.stdout, "bộ TC sạch khi đủ normal + abnormal", r.stdout)
    r = qa(proj, "select", "smoke")
    check("TC-DK-001" in r.stdout and "TC-DK-002" not in r.stdout, "select smoke theo Tag", r.stdout)

    print("\n[6] qa_check new-run + run")
    r = qa(proj, "new-run", "full", "all")
    rid0 = r.stdout.split("run-id: ")[1].split()[0] if "run-id: " in r.stdout else ""
    r0 = qa(proj, "run", rid0)
    check("chưa có tiêu chí đạt được người dùng chốt" in r0.stdout and "CHƯA KẾT LUẬN" in r0.stdout,
          "SCOPE chưa chốt tiêu chí → run không kết luận (không có con số mặc định)", r0.stdout)
    check("chưa có tiêu chí" in r.stderr, "new-run cảnh báo tiêu chí chưa chốt", r.stderr)
    shutil.rmtree(proj / "qa/runs" / rid0)
    scope.write_text(scope.read_text().replace("- Bug mở không được phép: \n", "- Bug mở không được phép: S1, S2\n")
                     .replace("- Tỉ lệ PASS tối thiểu: \n", "- Tỉ lệ PASS tối thiểu: 95%\n")
                     .replace("- Tỉ lệ BLOCKED tối đa: \n", "- Tỉ lệ BLOCKED tối đa: 5%\n")
                     .replace("- Trạng thái: NHÁP", "- Trạng thái: CHỐT"))
    r = qa(proj, "new-run", "full", "all")
    run_id = r.stdout.split("run-id: ")[1].split()[0] if "run-id: " in r.stdout else ""
    check(r.returncode == 0 and run_id, "new-run tạo run", r.stdout + r.stderr)
    log = proj / "qa/runs" / run_id / "RUNLOG.md"
    r = qa(proj, "run", run_id)
    check("CHƯA KẾT LUẬN" in r.stdout, "TC chưa chạy → CHƯA KẾT LUẬN", r.stdout)
    t = log.read_text()
    t = t.replace("| TC-DK-001 | CHƯA CHẠY | | | |", f"| TC-DK-001 | PASS | 2026-09-23 | qa/evidence/{run_id}/TC-DK-001/ | |")
    t = t.replace("| TC-DK-002 | CHƯA CHẠY | | | |", f"| TC-DK-002 | PASS | 2026-09-23 | qa/evidence/{run_id}/TC-DK-002/ | |")
    log.write_text(t)
    r = qa(proj, "run", run_id)
    check(r.returncode == 1 and "không tồn tại" in r.stdout, "PASS không có bằng chứng → lỗi", r.stdout)
    for tid in ("TC-DK-001", "TC-DK-002"):
        d = proj / "qa/evidence" / run_id / tid
        d.mkdir(parents=True, exist_ok=True)
        (d / "01.txt").write_text("Page URL: https://staging.example.test/dang-ky\n")
    r = qa(proj, "run", run_id)
    check(r.returncode == 0 and "KẾT LUẬN: ĐẠT" in r.stdout, "đủ bằng chứng, 100% PASS → ĐẠT", r.stdout)
    log.write_text(log.read_text().replace(f"| TC-DK-002 | PASS | 2026-09-23 | qa/evidence/{run_id}/TC-DK-002/ | |",
                                           f"| TC-DK-002 | FAIL | 2026-09-23 | qa/evidence/{run_id}/TC-DK-002/ | BUG-001 |"))
    r = qa(proj, "run", run_id)
    check(r.returncode == 1 and "BUG-001 không có trong BUGS.md" in r.stdout, "FAIL trỏ bug không tồn tại → lỗi", r.stdout)
    bugs = proj / "qa/BUGS.md"
    bugs.write_text(bugs.read_text() + f"""
## BUG-001 — Email sai định dạng vẫn tạo được tài khoản
- Severity: S2
- Trạng thái: mở
- TC: TC-DK-002
- Run: {run_id}
""")
    r = qa(proj, "run", run_id)
    check("KẾT LUẬN: KHÔNG ĐẠT" in r.stdout and "BUG-001 (S2)" in r.stdout, "bug S2 mở → KHÔNG ĐẠT", r.stdout)
    r = qa(proj, "status")
    check(r.returncode == 0 and "Bug mở: 1" in r.stdout and "Test case: 2" in r.stdout, "status tóm tắt đúng", r.stdout)

    print("\n[7] gen_matrix_tc")
    m = proj / "qa/ANALYSIS.md"
    m.write_text(m.read_text() + "\n| Hành động | owner | member | khách |\n|---|---|---|---|\n| Sửa đơn | ✓ | ✗ | ✗ |\n| Xem đơn | ✓ | ✓ | ✗ |\n")
    out = proj / "qa/testcases/phan-quyen.md"
    g = [sys.executable, ".claude/qa-scripts/gen_matrix_tc.py", "qa/ANALYSIS.md", "--feature", "QUYEN",
         "--target", "web", "--req", "REQ-DK-1", "--muc", "R1", "--out", str(out)]
    r = run(g, proj)
    check(r.returncode == 0 and out.read_text().count("## TC-QUYEN-") == 3, "sinh 1 TC mỗi ô ✗ (3 ô)", r.stdout + r.stderr)
    r = run(g, proj)
    check(out.read_text().count("## TC-QUYEN-") == 3 and "bỏ qua 3" in r.stdout, "chạy lại không sinh trùng", r.stdout)

    print("\n[8] các ca đã từng hỏng (review v3)")
    tcf.write_text(tcf.read_text() + "\n## TC-ĐK-9 — ID sai định dạng\n- REQ: REQ-DK-1\n")
    r = qa(proj, "tc")
    check("không đúng khuôn" in r.stdout, "tiêu đề TC sai định dạng bị báo, không lặng lẽ bỏ qua", r.stdout)
    tcf.write_text(tcf.read_text().replace("\n## TC-ĐK-9 — ID sai định dạng\n- REQ: REQ-DK-1\n", ""))
    viet = tc1.replace("TC-DK-001", "TC-ĐĂNGKÝ-001").replace("Ô email nhận giá trị", "Console không có lỗi JS")
    (proj / "qa/testcases/tieng-viet.md").write_text(viet)
    r = qa(proj, "tc")
    sel = qa(proj, "select", "TC-ĐĂNGKÝ-001")
    check("TC-ĐĂNGKÝ-001" in sel.stdout and "mơ hồ" not in r.stdout,
          "ID có chữ tiếng Việt được đếm; 'không có lỗi JS' không bị coi là mơ hồ", r.stdout + sel.stdout)
    (proj / "qa/testcases/tieng-viet.md").unlink()
    r = qa(proj, "new-run", "retest", "BUG-001")
    rid = r.stdout.split("run-id: ")[1].split()[0] if "run-id: " in r.stdout else ""
    rl = (proj / "qa/runs" / rid / "RUNLOG.md").read_text() if rid else ""
    check("| TC-DK-002 | CHƯA CHẠY" in rl and "TC-DK-001" not in rl, "new-run retest BUG-… chọn đúng TC của bug", r.stdout + r.stderr)
    check("Tỉ lệ PASS tối thiểu: 95%" in rl, "new-run chép tiêu chí đạt vào RUNLOG (đóng băng)", rl[:400])
    sc = scope.read_text()
    scope.write_text(sc.replace("Tỉ lệ PASS tối thiểu: 95%", "Tỉ lệ PASS tối thiểu: 10%"))
    (proj / "qa/runs" / rid / "RUNLOG.md").write_text(rl.replace("| TC-DK-002 | CHƯA CHẠY | | | |",
        f"| TC-DK-002 | BLOCKED | | | thiếu tài khoản |"))
    r = qa(proj, "run", rid)
    check("PASS ≥ 95%" in r.stdout, "sửa SCOPE sau khi tạo run không đổi tiêu chí của run", r.stdout)
    scope.write_text(sc)
    r = qa(proj, "new-run", "full", "khong-ton-tai")
    check(r.returncode == 1, "new-run với phạm vi không chọn được TC → báo lỗi, không tạo run rỗng", r.stdout + r.stderr)
    check(hook(proj, "guard_evidence.py", "Bash", {"command": "cp ~/Pictures/mau.png qa/sandbox/upload.png"}) == 0,
          "cho chép ảnh mẫu vào qa/sandbox (test upload)")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "git -C src commit -am x"}) == 2, "chặn git -C src commit")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "git -C src log --oneline"}) == 0, "cho git -C src log (đọc)")
    agent = (proj / ".claude/agents/qa-tester.md").read_text()
    check("mobile-mcp" not in agent, "qa-tester không tự khai server mobile riêng (tôn trọng cấu hình máy)")
    check('"--browser","chromium"' in agent, "qa-tester dùng chromium như phiên chính")
    tpl = (proj / "qa/testcases/_TEMPLATE.md").read_text()
    check("- Tag: \n" in tpl and "- Regression: không" in tpl, "khuôn TC không mặc định smoke/regression")

    r = qa(proj, "status")
    check("Quy trình: (chưa ghi)" in r.stdout, "trường để trống không bị đọc trượt sang dòng sau", r.stdout)
    wait = tc1.replace("TC-DK-001", "TC-DK-050").replace("- Tag: smoke\n", "").replace(
        'Hiện "Kiểm tra hộp thư", tài khoản ở trạng thái chờ kích hoạt', "(chờ trả lời #3)")
    tcf.write_text(tcf.read_text() + "\n" + wait)
    r = qa(proj, "new-run", "full", "all")
    rid2 = r.stdout.split("run-id: ")[1].split()[0] if "run-id: " in r.stdout else ""
    rl2 = (proj / "qa/runs" / rid2 / "RUNLOG.md").read_text() if rid2 else ""
    check("TC-DK-050" not in rl2 and "chờ trả lời" in r.stderr, "TC còn (chờ trả lời) không được đưa vào run", r.stdout + r.stderr)

    rl3 = (proj / "qa/runs" / rid / "RUNLOG.md").read_text().replace("| TC-DK-002 | BLOCKED | | | thiếu tài khoản |",
                                                                     "| TC-DK-002 | BLOCKED (chờ trả lời #2) | | | |")
    (proj / "qa/runs" / rid / "RUNLOG.md").write_text(rl3)
    r = qa(proj, "run", rid)
    check("không hợp lệ" not in r.stdout and "không ghi lý do" not in r.stdout,
          "kết quả có chú thích `BLOCKED (chờ trả lời #2)` được hiểu đúng", r.stdout)

    print("\n[9] kỹ thuật: pairwise · trace · R1 ≥ 2 kỹ thuật")
    import itertools
    pw = run([sys.executable, ".claude/qa-scripts/pairwise.py", "B=Chrome,Firefox,Safari,Edge", "OS=Windows,macOS,Linux",
              "Vai=admin,member,guest", "L=vi,en", "--khong", "Safari&Windows", "--khong", "Safari&Linux"], proj)
    rows = [l.strip("|").split("|")[1:] for l in pw.stdout.splitlines() if l.startswith("| ") and not l.startswith("| #")]
    rows = [[c.strip() for c in r] for r in rows]
    vals = [["Chrome", "Firefox", "Safari", "Edge"], ["Windows", "macOS", "Linux"], ["admin", "member", "guest"], ["vi", "en"]]
    need = {(i, a, j, b) for i, j in itertools.combinations(range(4), 2) for a in vals[i] for b in vals[j]
            if not ({a, b} in ({"Safari", "Windows"}, {"Safari", "Linux"}))}
    got = {(i, r[i], j, r[j]) for r in rows for i, j in itertools.combinations(range(4), 2)}
    check(pw.returncode == 0 and need <= got, "pairwise phủ mọi cặp hợp lệ", pw.stdout + pw.stderr)
    check(not any(r[0] == "Safari" and r[1] in ("Windows", "Linux") for r in rows), "pairwise tôn trọng ràng buộc --khong")
    check(0 < len(rows) < 30, f"pairwise gọn hơn tích đầy đủ ({len(rows)} dòng < 60)")
    full = run([sys.executable, ".claude/qa-scripts/pairwise.py", "A=1,2", "B=x,y", "--khong", "2&y", "--tat-ca"], proj)
    check("Tích đầy đủ: 3 dòng" in full.stdout, "pairwise --tat-ca bỏ tổ hợp cấm", full.stdout)
    r = qa(proj, "trace", "--write")
    check((proj / "qa/TRACE.md").exists() and "| REQ-DK-1 |" in r.stdout and "TC-DK-001" in r.stdout,
          "trace --write sinh ma trận truy vết", r.stdout)
    r = qa(proj, "tc")
    check("REQ-DK-1: mức R1 nhưng TC mới thuộc" in r.stdout, "cảnh báo REQ R1 chưa đủ 2 họ kỹ thuật", r.stdout)
    t = tcf.read_text().replace("- Mức: R1\n- Nguồn: REQ-DK-1", "- Mức: R1\n- Kỹ thuật: phân vùng, giá trị biên\n- Nguồn: REQ-DK-1", 1)
    tcf.write_text(t)
    r = qa(proj, "tc")
    pq = proj / "qa/testcases/phan-quyen.md"; pq_txt = pq.read_text(); pq.unlink()   # TC phân quyền (họ logic) tạm tách ra
    r = qa(proj, "tc")
    check("REQ-DK-1: mức R1 nhưng TC mới thuộc 1 họ" in r.stdout, "phân vùng + giá trị biên cùng một họ → R1 vẫn chưa đủ", r.stdout)
    pq.write_text(pq_txt)
    tcf.write_text(t.replace("- Kỹ thuật: phân vùng, giá trị biên", "- Kỹ thuật: giá trị biên, chuyển trạng thái", 1))
    r = qa(proj, "tc")
    check("REQ-DK-1: mức R1 nhưng" not in r.stdout, "hết cảnh báo khi R1 có kỹ thuật thuộc ≥ 2 họ", r.stdout)
    tcf.write_text(tcf.read_text().replace("- Kỹ thuật: giá trị biên, chuyển trạng thái", "- Kỹ thuật: gia tri bien", 1))
    r = qa(proj, "tc")
    check("kỹ thuật `gia tri bien` không có trong danh mục" in r.stdout, "tên kỹ thuật lạ bị cảnh báo", r.stdout)
    tcf.write_text(tcf.read_text().replace("- Kỹ thuật: gia tri bien", "- Kỹ thuật: giá trị biên, chuyển trạng thái", 1))
    scope.write_text(sc.replace("| REQ-DK-1 | Đăng ký | web | R1 | chức năng |", "| REQ-DK-1 | Đăng ký | web | | chức năng |"))
    r = qa(proj, "tc")
    check("REQ-DK-1: chưa có mức R người dùng xác nhận" in r.stdout,
          "SCOPE không ghi mức → nhắc hỏi người dùng, không tự suy mức từ TC", r.stdout)
    scope.write_text(sc)
    for f in ["ky-thuat/use-case.md", "ky-thuat/to-hop.md", "ky-thuat/oracle.md", "ky-thuat/review-tc.md", "ky-thuat/hop-trang.md"]:
        check((proj / ".claude/skills/qa-testcase-design" / f).exists(), f"cài kèm {f}")
    check((proj / ".claude/skills/qa-knowledge/analysis-review.md").exists() and (proj / "qa/runs/_EXPLORE-TEMPLATE.md").exists(),
          "cài kèm analysis-review.md + khuôn phiên khám phá")

    print("\n[10] tham chiếu file/skill/lệnh/§ ở mọi công đoạn (cài mới)")
    fresh = tmp / "cai-moi"
    fresh.mkdir()
    run([sys.executable, str(REPO / "install.py"), str(fresh)], tmp)
    rc = run([sys.executable, str(REPO / "tests/refcheck.py"), str(fresh)], tmp)
    check(rc.returncode == 0, "mọi tham chiếu trong lệnh/agent/skill/khuôn trỏ tới thứ có thật", rc.stdout + rc.stderr)
    broken = fresh / ".claude/commands/qa-tmp.md"
    broken.write_text("Nạp skill `qa-khong-co` · xem `ky-thuat/khong-co.md` · chạy `/qa-khong-co` · ANALYSIS §99\n")
    rc = run([sys.executable, str(REPO / "tests/refcheck.py"), str(fresh)], tmp)
    check(rc.returncode == 1 and rc.stdout.count("qa-tmp.md") >= 4, "refcheck bắt được skill/file/lệnh/mục không tồn tại", rc.stdout)
    broken.unlink()

    print("\n[11] các lỗi review cuối (script, hook, cài đặt)")
    bugs.write_text(bugs.read_text().replace("- Trạng thái: mở", "- Trạng thái: đã sửa (chờ test lại)"))
    r = qa(proj, "status")
    check("Bug mở: 1" in r.stdout, "bug 'đã sửa (chờ test lại)' vẫn tính là còn mở", r.stdout)
    bugs.write_text(bugs.read_text().replace("- Trạng thái: đã sửa (chờ test lại)", "- Trạng thái: mở"))
    r = qa(proj, "new-run", "full", "TC-DK-001")
    rid3 = r.stdout.split("run-id: ")[1].split()[0]
    l3 = proj / "qa/runs" / rid3 / "RUNLOG.md"
    (proj / "qa/evidence" / rid3 / "TC-DK-001").mkdir(parents=True, exist_ok=True)
    (proj / "qa/evidence" / rid3 / "TC-DK-001" / "a.txt").write_text("x")
    l3.write_text(l3.read_text().replace("| TC-DK-001 | CHƯA CHẠY | | | |", "| TC-DK-001 | PASS | 2026-09-23 | qa/evidence/ | |"))
    r = qa(proj, "run", rid3)
    check("không nằm trong qa/evidence/" in r.stdout, "ô bằng chứng trỏ thư mục chung → không được tính", r.stdout)
    l3.write_text(l3.read_text().replace("| qa/evidence/ |", f"| [ảnh](qa/evidence/{rid3}/TC-DK-001/a.txt) |"))
    r = qa(proj, "run", rid3)
    check("TC-DK-001: PASS nhưng" not in r.stdout, "ô bằng chứng dạng link markdown được hiểu đúng", r.stdout)
    for name, at in (("2026-09-23-full-9", "23:50"), ("2026-09-23-full-10", "23:55")):
        d = proj / "qa/runs" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "RUNLOG.md").write_text(f"- Bắt đầu: 2099-01-01 {at}\n")
    r = qa(proj, "run")
    check("2026-09-23-full-10" in r.stdout or "full-10" in r.stdout, "run mới nhất chọn theo thời điểm bắt đầu, không theo chữ cái", r.stdout + r.stderr)
    for name in ("2026-09-23-full-10", "2026-09-23-full-9"):
        shutil.rmtree(proj / "qa/runs" / name)
    sc2 = scope.read_text()
    scope.write_text(sc2.replace("| REQ-DK-1 | Đăng ký | web | R1 | chức năng |", "| REQ-DK-1, REQ-DK-2 | Đăng ký \\| đăng nhập | web | R1 | chức năng |"))
    r = qa(proj, "trace")
    check("| REQ-DK-2 |" in r.stdout and "REQ-DK-1, REQ-DK-2" not in r.stdout, "nhiều REQ một ô được tách đúng", r.stdout)
    r = qa(proj, "tc")
    check("REQ-DK-1: SCOPE §2 chưa có mức" not in r.stdout, "ô có \\| không làm lệch cột Mức", r.stdout)
    scope.write_text(sc2)
    bom = proj / "qa/testcases/bom.md"
    bom.write_text("\ufeff" + tc1.replace("TC-DK-001", "TC-BOM-001"), encoding="utf-8")
    (proj / "qa/testcases/h3.md").write_text("### TC-H3-001 — tiêu đề cấp 3\n- REQ: REQ-DK-1\n")
    r = qa(proj, "select", "TC-BOM-001")
    check("TC-BOM-001" in r.stdout, "file TC có BOM vẫn đếm TC đầu tiên", r.stdout + r.stderr)
    r = qa(proj, "tc")
    check("### TC-H3-001" in r.stdout, "tiêu đề `### TC-…` bị báo, không lặng lẽ bỏ qua", r.stdout)
    bom.unlink(); (proj / "qa/testcases/h3.md").unlink()
    an = proj / "qa/ANALYSIS.md"
    an0 = an.read_text()
    an.write_text(an0.replace("| | | | | | |\n\n## 4.", "| REQ-DK-1 | Đăng ký | từ code: email bắt buộc (chờ trả lời #9) | web | app.js:1 | |\n\n## 4.", 1))
    r = qa(proj, "new-run", "full", "TC-DK-001")
    check(r.returncode == 1 and "chờ trả lời" in r.stderr, "TC dựa trên REQ còn chờ xác nhận không được đưa vào run", r.stdout + r.stderr)
    an.write_text(an0)
    mx = proj / "qa/mx.md"
    mx.write_text("| Hành động | admin | khách |\n|---|---|---|\n| Xoá | ✓ | ✗ (403) |\n| Sửa | ✓ | ✖️ |\n| Xem | ✓ | ? |\n")
    g2 = run([sys.executable, ".claude/qa-scripts/gen_matrix_tc.py", "qa/mx.md", "--feature", "ĐƠN", "--target", "web",
              "--req", "REQ-DK-1", "--muc", "R2"], proj)
    check(g2.stdout.count("## TC-ĐƠN-") == 2 and "ô không nhận ra" in g2.stderr,
          "gen_matrix: ô `✗ (403)`/`✖️` sinh TC, tên tính năng tiếng Việt giữ nguyên, ô lạ bị báo", g2.stdout[:300] + g2.stderr)
    import time
    args12 = [f"Q{i}=" + ",".join(f"{c}{i}" for c in "abcde") for i in range(12)]
    t0 = time.time()
    pw2 = run([sys.executable, ".claude/qa-scripts/pairwise.py", *args12, "--khong", "a0&a1", "--khong", "b2&b3"], proj)
    check(pw2.returncode == 0 and time.time() - t0 < 5, f"pairwise 12 tham số × 5 giá trị chạy nhanh ({time.time() - t0:.2f}s)", pw2.stderr)
    check(hook(proj, "guard_evidence.py", "mcp__browser__browser_take_screenshot", {"filename": "01.png"}) == 2,
          "chặn tên file trần (Playwright ghi ra gốc dự án)")
    check(hook(proj, "guard_evidence.py", "mcp__browser-tester__browser_take_screenshot", {"filename": "/tmp/x.png"}) == 2,
          "hook áp cả server riêng của tester")
    check(hook(proj, "guard_evidence.py", "Bash", {"command": "cp logo.png src/assets/logo.png"}) == 0,
          "không chặn việc thường của dev (chép ảnh vào src)")
    check(hook(proj, "guard_evidence.py", "Bash", {"command": "cp qa/evidence/r1/TC-A-001/01.png ~/Desktop/"}) == 2,
          "chặn chép bằng chứng ra thư mục ngoài dự án")
    qa_md.write_text(qa_md.read_text().replace("- Chỉ đọc: src", "- Chỉ đọc: .."))
    check(hook(proj, "guard_readonly.py", "Write", {"file_path": str(proj / "qa/testcases/x.md")}) == 0, "`Chỉ đọc: ..` vẫn ghi được qa/")
    qa_md.write_text(qa_md.read_text().replace("- Chỉ đọc: ..", "- Chỉ đọc: src"))
    check(hook(proj, "guard_readonly.py", "Bash", {"command": 'cd src && grep -rn "=>" .'}) == 0, "grep có `=>` trong chuỗi không bị chặn nhầm")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "git -C src branch"}) == 0, "git branch (liệt kê) không bị chặn")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "(cd src && rm app.js)"}) == 2, "chặn rm trong subshell")
    ps_block = [r"Remove-Item src\app.js", r"Remove-Item -Path .\src -Recurse -Force", r"'x' | Out-File src/a.txt",
                r"Set-Content -Path src\a.txt -Value x -Encoding utf8", r"echo x > src\a.txt",
                r"Copy-Item qa\a.txt -Destination src\b.txt", r"New-Item -ItemType File -Path src -Name b.js",
                r"Invoke-WebRequest https://x -OutFile src\y.zip", r"Set-Location src; ni b.js", r'cmd /c "del /q src\app.js"',
                r'powershell -Command "Remove-Item src\app.js"', r"[IO.File]::WriteAllText('src\a.js', 'x')",
                r"$d = 'src'; Remove-Item $d\a.js", r"Get-ChildItem src | ForEach-Object { Remove-Item src\a.js }"]
    ps_pass = [r"Get-Content src\app.js", r"Copy-Item src\app.js qa\testdata\x", r"Set-Content qa\x.md -Value 1 -Encoding utf8",
               r"python .claude/qa-scripts/qa_check.py status 2>$null", "git commit -m @'\nrm src/a.js > src/x\n'@",
               r"Get-ChildItem src -Recurse | Select-Object Name", r'cmd /c "dir src"']
    bad_ps = [c for c in ps_block if hook(proj, "guard_readonly.py", "PowerShell", {"command": c}) != 2] + \
             [c for c in ps_pass if hook(proj, "guard_readonly.py", "PowerShell", {"command": c}) != 0]
    check(not bad_ps, f"PowerShell: chặn {len(ps_block)} kiểu ghi vào src, cho qua {len(ps_pass)} lệnh đọc/ghi qa/", "\n".join(bad_ps))
    ev = (proj / "qa/evidence/r1/TC-A-001/01.png").as_posix()
    bad_ev = [c for c, want in [(f"Copy-Item {ev} C:/Users/Public/a.png", 2),
                                (r"Copy-Item qa\evidence\r1\TC-A-001\01.png -Destination $env:TEMP\a.png", 2),
                                (r"Compress-Archive -Path qa\evidence -DestinationPath C:\Users\Public\ev.zip", 2),
                                (r"Copy-Item qa\evidence\r1\TC-A-001\01.png qa\runs\a.png", 0),
                                (f"Copy-Item {ev} {(proj / 'qa/evidence/r2/a.png').as_posix()}", 0)]
              if hook(proj, "guard_evidence.py", "PowerShell", {"command": c}) != want]
    check(not bad_ev, "PowerShell: chặn chép/nén bằng chứng ra ngoài qa/, ổ đĩa C:/… trong qa/ vẫn cho qua", "\n".join(bad_ev))
    st3 = json.loads((proj / ".claude/settings.json").read_text())
    guards = [e for e in st3["hooks"]["PreToolUse"] if "guard_" in json.dumps(e["hooks"])]
    check(len(guards) == 2 and all("PowerShell" in e["matcher"].split("|") for e in guards),
          "settings: hook guard khớp cả tool PowerShell", json.dumps(guards)[:300])
    wrap = [h for e in st3["hooks"]["PreToolUse"] for h in e["hooks"] if "guard_readonly" in json.dumps(h)][0]
    miss = run([wrap["command"], *[a.replace("${CLAUDE_PROJECT_DIR}", str(tmp / "khong-co")) for a in wrap["args"]]], tmp,
               stdin=json.dumps({"tool_name": "Write", "tool_input": {"file_path": "/x"}}))
    check(miss.returncode == 0, "thiếu file script thì hook cho qua, không chặn mọi thao tác", miss.stderr)
    mj = proj / ".mcp.json"
    m = json.loads(mj.read_text()); m["mcpServers"]["browser"]["args"].append("--user-data-dir=/tmp/x"); mj.write_text(json.dumps(m))
    r = run([sys.executable, str(REPO / "install.py"), str(proj), "--update"], tmp)
    check("--user-data-dir=/tmp/x" in mj.read_text() and "giữ nguyên" in r.stdout, "--update không ghi đè server browser đã chỉnh tay", r.stdout)
    r = run([sys.executable, str(REPO / "install.py"), str(REPO / "kit")], tmp)
    check(r.returncode == 2, "không cho cài vào thư mục con của repo qa-agent", r.stderr)
    py39 = Path("/usr/bin/python3")
    if py39.exists():
        rc = run([str(py39), str(REPO / "tests/refcheck.py"), str(fresh)], tmp)
        check(rc.returncode == 0, "refcheck chạy được trên Python hệ thống (3.9)", rc.stdout + rc.stderr)


    print("\n[12] review lần 3: kết luận sai, parse, hook đa dòng, release")
    def mkrun(rows, crit, listed=None, name="2099-01-01-t", bug_md=None, extra=""):
        d = proj / "qa/runs" / name
        shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True)
        ids = listed if listed is not None else [r[0] for r in rows]
        body = (f"- Bắt đầu: 2099-01-01 00:00\n- Danh sách TC lúc tạo run: {', '.join(ids)}\n- Tiêu chí (test):\n{crit}{extra}\n"
                "| TC | Kết quả | Ngày | Bằng chứng | Bug / Lý do |\n|---|---|---|---|---|\n")
        for tid, res, note in rows:
            eid = tid.strip("*")                       # **TC-…** (in đậm trong RUNLOG) — `*` không hợp lệ trong tên thư mục Windows
            e = proj / "qa/evidence" / name / eid
            e.mkdir(parents=True, exist_ok=True); (e / "a.txt").write_text("x")
            body += f"| {tid} | {res} | 2099-01-01 | qa/evidence/{name}/{eid}/ | {note} |\n"
        (d / "RUNLOG.md").write_text(body)
        return name
    good = "  - Bug mở không được phép: S1, S2\n  - Tỉ lệ PASS tối thiểu: 95%\n  - Tỉ lệ BLOCKED tối đa: 5%\n"
    rid = mkrun([("TC-DK-001", "PASS", "")], good.replace("95%", "R1: 100%, R2: 95%"))
    r = qa(proj, "run", rid)
    check("CHƯA KẾT LUẬN" in r.stdout and "không đọc được" not in r.stdout.lower() or "cần đúng một số" in r.stdout,
          "`Tỉ lệ PASS tối thiểu: R1: 100%…` không bị đọc thành 1%", r.stdout)
    rid = mkrun([("TC-DK-001", "PASS", ""), ("TC-DK-002", "PASS", "")], good.replace("S1, S2", "S1–S3"))
    bugs0 = bugs.read_text()
    bugs.write_text(bugs0 + "\n## BUG-077 — lỗi S2 chỉ ghi ở RUNLOG\n- Severity: S2\n- Trạng thái: mở\n")
    rid = mkrun([("TC-DK-001", "PASS", ""), ("TC-DK-002", "FAIL", "BUG-077")], good.replace("S1, S2", "S1–S3"))
    r = qa(proj, "run", rid)
    check("KHÔNG ĐẠT" in r.stdout and "BUG-077" in r.stdout, "khoảng S1–S3 gồm S2; bug chỉ nhắc trong RUNLOG vẫn được xét", r.stdout)
    bugs.write_text(bugs0)
    rid = mkrun([("**TC-DK-001**", "PASS", "")], good, listed=["TC-DK-001", "TC-DK-002"])
    r = qa(proj, "run", rid)
    check("TC-DK-002: có trong danh sách lúc tạo run nhưng không còn dòng" in r.stdout and "CHƯA KẾT LUẬN" in r.stdout,
          "xoá dòng TC khỏi RUNLOG bị phát hiện; ID in đậm vẫn được đọc", r.stdout)
    rid = mkrun([("TC-DK-001", "PASS", ""), ("TC-DK-002", "SKIP", "không kịp")], good)
    r = qa(proj, "run", rid)
    check("SKIP phải trỏ dòng DECISIONS" in r.stdout, "SKIP không trỏ DECISIONS bị báo", r.stdout)
    shutil.rmtree(proj / "qa/runs" / "2099-01-01-t", ignore_errors=True)
    st_tc = proj / "qa/testcases/trang-thai.md"
    st_tc.write_text(tc1.replace("TC-DK-001", "TC-TT-001").replace('Hiện "Kiểm tra hộp thư"', 'Đơn hiện trạng thái "Chờ xác nhận"'))
    r = qa(proj, "select", "TC-TT-001")
    check("TC-TT-001" in r.stdout and "bỏ" not in r.stderr, "trạng thái nghiệp vụ \"Chờ xác nhận\" không bị coi là nhãn chờ", r.stdout + r.stderr)
    st_tc.write_text(tc1.replace("TC-DK-001", "TC-TT-001").replace("- REQ: REQ-DK-1", "- REQ: REQ-DK-1.2")
                     .replace("Ô email nhận giá trị", "Nhập <email của người dùng thật>"))
    r = qa(proj, "tc", "REQ-DK-1.2")
    check("chỗ trống `<email" in r.stdout, "TC còn chỗ trống <…> bị chặn", r.stdout)
    r2 = qa(proj, "trace")
    check("REQ-DK-1.2" in r2.stdout, "mã REQ có dấu chấm (REQ-DK-1.2) không bị cắt", r2.stdout)
    st_tc.unlink()
    r = qa(proj, "tc", "REQ-DK-1")
    check("REQ đang xét" in r.stdout and "(phạm vi: REQ-DK-1)" in r.stdout, "tc soát được theo phạm vi REQ", r.stdout)
    ids_all = qa(proj, "select", "all").stdout.split("\n")[1:]
    rid = mkrun([(t, "PASS", "") for t in ids_all if t.startswith("TC-")], good, name="2099-01-01-full")
    bugs.write_text(bugs0.replace("- Trạng thái: mở", "- Trạng thái: đóng") + "\n## BUG-088 — S1 ở chỗ khác\n- Severity: S1\n- Trạng thái: mở\n- TC: TC-KHAC-001\n")
    rr = mkrun([("TC-DK-001", "PASS", "")], good, name="2099-01-02-retest")
    r = qa(proj, "run", rr)
    check("NGOÀI phạm vi run này: BUG-088" in r.stdout and "chỉ trong phạm vi run này" in r.stdout,
          "run retest ĐẠT nhưng cảnh báo bug S1 ở ngoài phạm vi", r.stdout)
    sc_now = scope.read_text()
    scope.write_text(sc_now.replace("- Trạng thái: NHÁP", "- Trạng thái: CHỐT"))
    r = qa(proj, "release", rid, rr)
    check("KẾT LUẬN PHÁT HÀNH: KHÔNG ĐẠT" in r.stdout and "BUG-088" in r.stdout, "release gộp nhiều run và xét mọi bug mở mức cấm", r.stdout)
    scope.write_text(sc_now); bugs.write_text(bugs0)
    for n in (rid, rr):
        shutil.rmtree(proj / "qa/runs" / n, ignore_errors=True)
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "echo ok\nrm src/app.js"}) == 2, "hook chặn lệnh ghi ở dòng thứ hai")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "git -c user.name=a -C src commit -am x"}) == 2, "chặn git -c … -C src commit")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "git -C src branch --show-current"}) == 0, "git branch --show-current không bị chặn")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "python3 -c \"open('src/x','w').write('1')\""}) == 2, "chặn python -c ghi file")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": "grep -rl a src | xargs sed -i s/a/b/"}) == 2, "chặn xargs sed -i")
    check(hook(proj, "guard_readonly.py", "Bash", {"command": 'git commit -m "sửa; rm src/x"'}) == 0, "dấu ; trong nháy không bị tách nhầm")
    check(hook(proj, "guard_evidence.py", "Bash", {"command": "echo x\ncp qa/evidence/r1/TC-A-001/01.png /tmp/"}) == 2, "hook bằng chứng tách lệnh nhiều dòng")
    check(hook(proj, "guard_evidence.py", "Bash", {"command": "adb shell screencap -p /sdcard/s.png"}) == 0, "adb shell screencap (trên thiết bị) đi qua")
    check(hook(proj, "guard_evidence.py", "mcp__browser__browser_network_requests", {"filename": "/tmp/net.txt"}) == 2, "chặn log mạng ghi ra /tmp")
    pwu = run([sys.executable, ".claude/qa-scripts/pairwise.py", "X=1,2", "Y=a,b", "Z=p,q", "--khong", "X=1&Y=a", "--khong", "X=1&Y=b"], proj)
    check("X=1" in pwu.stderr, "pairwise báo giá trị bị ràng buộc loại hết", pwu.stderr)
    mx2 = proj / "qa/mx2.md"
    mx2.write_text("| Hành động | admin | khách |\n|---|---|---|\n| Sửa | ✓ | |\n")
    g3 = run([sys.executable, ".claude/qa-scripts/gen_matrix_tc.py", str(mx2), "--feature", "Q", "--target", "web", "--req", "REQ-DK-1"], proj)
    check(g3.returncode != 0, "gen_matrix bắt buộc --muc (mức người dùng chốt)", g3.stderr)
    g4 = run([sys.executable, ".claude/qa-scripts/gen_matrix_tc.py", str(mx2), "--feature", "Q", "--target", "web", "--req", "REQ-DK-1", "--muc", "R1"], proj)
    check("(trống)" in g4.stderr, "ô trống trong ma trận bị báo, không coi là cho phép", g4.stderr)
    stl = proj / ".claude/settings.json"
    r = run([sys.executable, str(REPO / "install.py"), str(proj), "--update", "--settings-local"], tmp)
    shared_guards = json.dumps(json.loads(stl.read_text())).count("guard_")
    local_guards = json.dumps(json.loads((proj / ".claude/settings.local.json").read_text())).count("guard_")
    check(shared_guards == 0 and local_guards == 2, "--settings-local chuyển hook sang settings.local.json, không nhân đôi", f"{shared_guards} {local_guards} {r.stdout}")
    run([sys.executable, str(REPO / "install.py"), str(proj), "--update", "--settings-shared"], tmp)
    check(json.dumps(json.loads(stl.read_text())).count("guard_") == 2, "--settings-shared chuyển về lại")
    bad = tmp / "bad-shape"; (bad / ".claude").mkdir(parents=True)
    (bad / ".claude/settings.json").write_text(json.dumps({"hooks": {"PreToolUse": {"x": 1}}}))
    r = run([sys.executable, str(REPO / "install.py"), str(bad)], tmp)
    check(r.returncode == 0 and "cấu trúc lạ" in r.stdout, "settings.json sai hình dạng → báo, không crash giữa chừng", r.stdout + r.stderr)

    print("\n[13] review lần 4: release, SCOPE nháp, tiêu chí lệch khuôn, mức theo SCOPE, lượt AI, hook")
    bugs0, sc0, qa0 = bugs.read_text(), scope.read_text(), (proj / "qa/QA.md").read_text()
    chot = sc0.replace("- Trạng thái: NHÁP", "- Trạng thái: CHỐT")
    scope.write_text(chot)
    rid = mkrun([("tc-dk-001", "PASS", "")], good, listed=["TC-DK-001"], name="2099-02-01-full",
                extra="")
    r = qa(proj, "run", rid)
    check("không có trong qa/testcases" not in r.stdout, "ID viết thường khớp đúng TC thật", r.stdout)
    rid = mkrun([("TC-DK-001", "PASS", "")], good, name="2099-02-01-full")
    lg = proj / "qa/runs" / rid / "RUNLOG.md"
    lg.write_text(lg.read_text().replace("- Tiêu chí (test):", "- Scope lúc tạo run: NHÁP\n- Tiêu chí (test):"))
    r = qa(proj, "run", rid)
    check("CHƯA KẾT LUẬN" in r.stdout and "NHÁP" in r.stdout, "run tạo khi SCOPE còn NHÁP → không kết luận", r.stdout)
    rid = mkrun([("TC-DK-001", "PASS", "")], good + "  - Tỉ lệ PASS tối thiểu (R1): 100%\n", name="2099-02-01-full")
    r = qa(proj, "run", rid)
    check("không đúng khuôn" in r.stdout and "CHƯA KẾT LUẬN" in r.stdout, "dòng tiêu chí lệch khuôn bị báo, không bỏ qua im lặng", r.stdout)
    rid = mkrun([("TC-DK-001", "PASS", ""), ("TC-DK-002", "FAIL", "BUG-099")], good.replace("S1, S2", "S1") + "  - Tỉ lệ PASS tối thiểu R1: 100%\n",
                name="2099-02-01-full")
    bugs.write_text(bugs0 + "\n## BUG-099 — x\n- Severity: S3\n- Trạng thái: mở\n- TC: TC-DK-002\n")
    t2 = tcf.read_text()
    tcf.write_text(t2.replace("- Mức: R1", "- Mức: R3"))
    r = qa(proj, "run", rid)
    check("tỉ lệ PASS R1 50.0% < 100%" in r.stdout, "tỉ lệ theo mức tính theo mức SCOPE đã chốt, không theo trường Mức của TC", r.stdout)
    tcf.write_text(t2); bugs.write_text(bugs0)
    ev = proj / "qa/evidence" / rid / "TC-DK-001"
    (ev / "buoc 1.png").write_text("x")
    lg = proj / "qa/runs" / rid / "RUNLOG.md"
    lg.write_text(lg.read_text().replace(f"| qa/evidence/{rid}/TC-DK-001/ |", f"| `qa/evidence/{rid}/TC-DK-001/buoc 1.png` |"))
    r = qa(proj, "run", rid)
    check("TC-DK-001: PASS nhưng" not in r.stdout, "tên file bằng chứng có dấu cách (trong backtick) được hiểu đúng", r.stdout)
    shutil.rmtree(proj / "qa/runs" / rid, ignore_errors=True)
    old = proj / "qa/SCOPE-dot1.md"
    old.write_text("## 2. Trong phạm vi\n| REQ | Mô tả | Target | Mức | Loại |\n|---|---|---|---|---|\n| REQ-OLD-1 | cũ | web | R2 | x |\n")
    (proj / "qa/testcases/cu.md").write_text(tc1.replace("TC-DK-001", "TC-OLD-001").replace("REQ-DK-1", "REQ-OLD-1").replace("- Tag: smoke\n", "")
                                             .replace("- Mức: R1", "- Mức: R2"))
    ids_all = [t for t in qa(proj, "select", "all").stdout.split("\n")[1:] if t.startswith("TC-")]
    ra = mkrun([(t, "PASS", "") for t in ids_all], good, name="2099-03-01-full")
    rg = mkrun([("TC-OLD-001", "FAIL", "BUG-098")], good, name="2099-03-02-reg")
    bugs.write_text(bugs0 + "\n## BUG-098 — hồi quy\n- Severity: S3\n- Trạng thái: mở\n- TC: TC-OLD-001\n")
    r = qa(proj, "release", ra, rg)
    check("KẾT LUẬN PHÁT HÀNH: KHÔNG ĐẠT" in r.stdout and f"{len(ids_all) + 1} TC" in r.stdout,
          "release tính cả TC regression của REQ cũ (FAIL làm tụt tỉ lệ)", r.stdout)
    lg = proj / "qa/runs" / ra / "RUNLOG.md"
    lg.write_text(lg.read_text().replace("Tỉ lệ PASS tối thiểu: 95%", "Tỉ lệ PASS tối thiểu: 100%"))
    r = qa(proj, "release", ra, rg)
    check("khác SCOPE hiện tại" in r.stdout, "release báo khi tiêu chí đóng băng trong RUNLOG khác SCOPE", r.stdout)
    for n in (ra, rg):
        shutil.rmtree(proj / "qa/runs" / n, ignore_errors=True)
    old.unlink(); (proj / "qa/testcases/cu.md").unlink(); bugs.write_text(bugs0)
    rs = mkrun([("TC-DK-001", "PASS", "")], good, name="2099-04-01-smoke")
    r = qa(proj, "run", rs)
    check("chỉ trong phạm vi run này" in r.stdout, "run chỉ phủ một phần SCOPE → ĐẠT kèm \"chỉ trong phạm vi run\"", r.stdout)
    shutil.rmtree(proj / "qa/runs" / rs, ignore_errors=True)
    (proj / "qa/QA.md").write_text(qa0.replace("| | | | |\n\n## Môi trường", "| bot | ai | https://x | |\n\n## Môi trường", 1))
    ai_tc = proj / "qa/testcases/bot.md"
    ai_tc.write_text(tc1.replace("TC-DK-001", "TC-BOT-001").replace("- Target: web", "- Target: bot"))
    ra = mkrun([("TC-BOT-001", "PASS", "")], good + "  - Test AI — N mỗi ca: 3\n", name="2099-05-01-full")
    e = proj / "qa/evidence" / ra / "TC-BOT-001"
    (e / "01-luot-1.txt").write_text("x"); (e / "01-luot-1.png").write_text("x"); (e / "cham-cac-luot.md").write_text("x")
    r = qa(proj, "run", ra)
    check("cần 3 lượt, bằng chứng mới có 1" in r.stdout, "đếm lượt AI theo số k khác nhau của transcript, không đếm ảnh/file chấm", r.stdout)
    (e / "02-lượt-2.md").write_text("x"); (e / "03-LUOT-3.txt").write_text("x")
    r = qa(proj, "run", ra)
    check("TC AI cần" not in r.stdout, "nhận cả `lượt`/`LUOT` khi đủ N", r.stdout)
    shutil.rmtree(proj / "qa/runs" / ra, ignore_errors=True); ai_tc.unlink(); (proj / "qa/QA.md").write_text(qa0)
    ph = proj / "qa/testcases/ph.md"
    ph.write_text(tc1.replace("TC-DK-001", "TC-PH-001").replace("Ô email nhận giá trị", "Hiện chữ đậm <b>OK</b>, tổng < 100 và > 0"))
    r = qa(proj, "tc", "ph")
    check("chỗ trống" not in r.stdout, "không báo nhầm <b> hay \"< 100 và >\" là chỗ trống", r.stdout)
    ph.unlink()
    r = qa(proj, "tc", "khong-co-tinh-nang")
    check(r.returncode == 1 and "không phải REQ" in r.stdout, "tc với phạm vi gõ sai → báo lỗi, không \"sạch\"", r.stdout)
    scope.write_text(sc0)
    bad2 = tmp / "bad-shape2"; (bad2 / ".claude").mkdir(parents=True)
    (bad2 / ".claude/settings.json").write_text(json.dumps({"hooks": {"PreToolUse": ["echo x"]}}))
    r = run([sys.executable, str(REPO / "install.py"), str(bad2)], tmp)
    check(r.returncode == 0 and "cấu trúc lạ" in r.stdout, "PreToolUse chứa chuỗi → báo, không crash", r.stdout + r.stderr)
    mx3 = proj / "qa/mx3.md"
    mx3.write_text("| Hành động | admin | khách |\n|---|---|---|\n| Sửa | ✓ (chỉ của mình) | Có điều kiện |\n")
    g5 = run([sys.executable, ".claude/qa-scripts/gen_matrix_tc.py", str(mx3), "--feature", "Q", "--target", "web", "--req", "REQ-DK-1", "--muc", "R1"], proj)
    check(g5.stderr.count("ô không nhận ra") == 2, "ô có điều kiện (\"✓ (chỉ của mình)\", \"Có điều kiện\") bị báo để hỏi", g5.stderr)
    pw3 = run([sys.executable, ".claude/qa-scripts/pairwise.py", "A=1,2", "A=3,4"], proj)
    check(pw3.returncode != 0 and "trùng" in (pw3.stderr + pw3.stdout), "pairwise từ chối tên tham số trùng", pw3.stderr)
    HOOK_CASES = [
        (0, "guard_readonly.py", "cd src && npm test 2>&1 | tail -20"), (0, "guard_readonly.py", "cd src && make >&2"),
        (2, "guard_readonly.py", "echo x >| src/a"), (2, "guard_readonly.py", "perl -pi -e s/a/b/ src/a"),
        (2, "guard_readonly.py", "sed -Ei s/a/b/ src/a"), (2, "guard_readonly.py", "sed --in-place s/a/b/ src/a"),
        (2, "guard_readonly.py", "git checkout ."), (2, "guard_readonly.py", "git reset --hard"),
        (2, "guard_readonly.py", "git clean -fdx"), (2, "guard_readonly.py", "git stash"),
        (0, "guard_readonly.py", "git status && git log --oneline -3 && git diff"),
        (0, "guard_readonly.py", "git add qa/testcases && git commit -m 'thêm TC'"),
        (2, "guard_readonly.py", "find . -name '*.orig' -delete"), (2, "guard_readonly.py", "for f in a; do rm src/app.js; done"),
        (2, "guard_readonly.py", "if true; then rm src/app.js; fi"), (2, "guard_readonly.py", "true & rm src/app.js"),
        (2, "guard_readonly.py", "echo x |& tee src/a"), (2, "guard_readonly.py", "export F=src/a; rm $F"),
        (2, "guard_readonly.py", "rm ${F:-src/a}"), (2, "guard_readonly.py", "env FOO=1 rm src/app.js"),
        (2, "guard_readonly.py", "sudo -u me rm src/app.js"), (2, "guard_readonly.py", "timeout 5 rm src/app.js"),
        (2, "guard_readonly.py", "bash -lc 'rm src/app.js'"), (2, "guard_readonly.py", "echo $(rm src/app.js)"),
        (2, "guard_readonly.py", "cp -rt src a.txt"), (2, "guard_readonly.py", "curl -sSo src/x http://x"),
        (2, "guard_readonly.py", "cat > qa/n.md <<'EOF'\nIt's\nEOF\nrm src/app.js"),
        (0, "guard_readonly.py", "cat > qa/n.md <<'EOF'\nrm src/app.js\nEOF"), (2, "guard_readonly.py", "rm s*/app.js"),
        (0, "guard_readonly.py", "ls qa | xargs -I{} cp src/{} qa/sandbox/"), (0, "guard_readonly.py", "git -C src clean -nd"),
        (0, "guard_readonly.py", "git -C src tag --contains HEAD"), (0, "guard_readonly.py", "cd src; popd; rm qa/x"),
        (0, "guard_readonly.py", "pytest -q && cat src/app.js && grep -rn x src"),
        (0, "guard_evidence.py", "ls qa/evidence 2>/dev/null"), (0, "guard_evidence.py", "ls qa/evidence > /tmp/list.txt"),
        (0, "guard_evidence.py", "cat > qa/notes.md <<'EOF'\ncp qa/evidence/r1 /tmp/\nEOF"),
        (2, "guard_evidence.py", "tar -C qa -czf /tmp/ev.tgz evidence"), (2, "guard_evidence.py", "ffmpeg -i qa/evidence/r1/v.mp4 /tmp/x.gif"),
        (2, "guard_evidence.py", "xcrun simctl io booted screenshot /tmp/a"),
    ]
    wrong = [f"{g} `{c}` → {hook(proj, g, 'Bash', {'command': c})} (cần {e_})" for e_, g, c in HOOK_CASES
             if hook(proj, g, "Bash", {"command": c}) != e_]
    check(not wrong, f"{len(HOOK_CASES)} ca đối kháng của hook (lọt + chặn nhầm) đều đúng", "\n".join(wrong))

    print("\n[14] review lần 5: hook chặn nhầm việc thường, batch mobile, cờ dài, payload HTML, ID chữ thường")
    ev_abs = str(proj / "qa/evidence/r1/TC-A-001")
    MCP_CASES = [
        (0, "mcp__mobile__mobile_install_app", {"device": "x", "path": "/tmp/build/app.apk"}),
        (2, "mcp__mobile__mobile_batch_commands", {"steps": [{"name": "mobile_save_screenshot", "arguments": {"saveTo": "/tmp/a.png"}}]}),
        (2, "mcp__mobile__mobile_batch_commands", {"steps": [{"name": "mobile_start_screen_recording", "arguments": {}}]}),
        (0, "mcp__mobile__mobile_batch_commands", {"steps": [{"name": "mobile_save_screenshot", "arguments": {"saveTo": ev_abs + "/01.png"}},
                                                             {"name": "mobile_install_app", "arguments": {"path": "/tmp/app.apk"}}]}),
        (2, "mcp__mobile__mobile_save_screenshot", {"saveTo": "/tmp/a.png"}),
    ]
    wrong = [f"{t} {ti} → {hook(proj, 'guard_evidence.py', t, ti)} (cần {e_})" for e_, t, ti in MCP_CASES
             if hook(proj, "guard_evidence.py", t, ti) != e_]
    check(not wrong, "cài app mobile (path là đầu vào) đi qua; từng bước mobile_batch_commands được soi", "\n".join(wrong))
    CASES5 = [
        (0, "guard_readonly.py", "git checkout -b qa/tc-moi"), (0, "guard_readonly.py", "git switch -c qa/tc-moi"),
        (2, "guard_readonly.py", "git checkout -b x origin/main"), (2, "guard_readonly.py", "git pull --rebase"),
        (0, "guard_readonly.py", "(cd src && ls); touch qa/x"), (2, "guard_readonly.py", "(cd qa && ls); rm src/app.js"),
        (2, "guard_readonly.py", "(cd src && rm app.js)"), (0, "guard_readonly.py", "echo $(cd src; ls) > qa/list.txt"),
        (0, "guard_readonly.py", "tee qa/x < src/app.js"), (0, "guard_readonly.py", "wc -l < src/app.js > qa/n.txt"),
        (2, "guard_evidence.py", "tar --file=/tmp/e.tgz -c qa/evidence/r1"), (2, "guard_evidence.py", "tar -c --file /tmp/e.tgz qa/evidence/r1"),
        (2, "guard_evidence.py", "cp --target-directory=/tmp qa/evidence/r1/TC-A-001/01.png"),
        (0, "guard_evidence.py", "(cd qa && cp evidence/r1/TC-A-001/01.png evidence/r2/)"),
        (0, "guard_evidence.py", "cp qa/sandbox/a/out.json qa/evidence/r/T/01-out.json 2>/dev/null"),
        (2, "guard_evidence.py", "cp qa/evidence/r1/TC-A-001/01.png /tmp/ 2>/dev/null"),
        (2, "guard_readonly.py", "rm src/app.js 2>/dev/null"), (2, "guard_readonly.py", "npm test 2> src/err.log"),
        (0, "guard_readonly.py", "cp src/app.js qa/sandbox/ 2>&1"),
        (2, "guard_evidence.py", "cat < qa/evidence/r1/TC-A-001/01.png > /tmp/o"),
        (2, "guard_evidence.py", "base64 < qa/evidence/r1/TC-A-001/01.png > /tmp/o"),
        (2, "guard_evidence.py", "(cat qa/evidence/r1/TC-A-001/01.png) > /tmp/o.png"),
        (2, "guard_evidence.py", "(cd qa/evidence/r1/TC-A-001 && cat 01.png) > /tmp/o.png"),
        (2, "guard_evidence.py", "(cd qa && tar czf - evidence) > /tmp/ev.tgz"),
        (0, "guard_evidence.py", "(cd qa && ls evidence) > /tmp/list.txt"),
        (2, "guard_evidence.py", "for d in a; do (cd /tmp && ls); done; cp qa/evidence/r1/TC-A-001/01.png /tmp/o.png"),
        (0, "guard_evidence.py", "mv qa/evidence/r1/TC-A-001/a.png qa/evidence/r1/TC-A-001/b.png 2>/dev/null"),
        (0, "guard_readonly.py", "for d in a b; do (cd src && ls); done; touch notes.txt"),
        (0, "guard_readonly.py", "if [ -d src ]; then (cd src && ls); fi; echo hi > out.txt"),
        (0, "guard_readonly.py", "time (cd src && make); echo done > build.log"),
        (0, "guard_readonly.py", "! (cd src && grep -q x a); echo $? > rc.txt"),
        (0, "guard_readonly.py", "{ (cd src && ls); } ; touch x"),
        (2, "guard_readonly.py", "cp qa/x src/a 2>/dev/null"), (2, "guard_readonly.py", "rsync -a out/ src/ 2>err.log"),
        (0, "guard_readonly.py", "V=$(cd src && git rev-parse HEAD); echo $V > qa/v.txt"),
        (0, "guard_readonly.py", "V=$(cd src && git log -1 --format=%h); echo \"$V\" > notes.txt"),
        (2, "guard_readonly.py", "echo $(rm src/app.js)"), (2, "guard_readonly.py", "x=$(echo $(rm src/app.js))"),
        (2, "guard_readonly.py", "cd src && git checkout -b feat"), (2, "guard_readonly.py", "git -C src switch -c feat"),
        (0, "guard_readonly.py", "a=(x y); echo ${a[0]} > qa/a.txt"), (0, "guard_readonly.py", "echo $((1+2)) > qa/n.txt"),
        (2, "guard_readonly.py", 'OUT="$(cd src && git checkout main 2>&1)"'), (2, "guard_readonly.py", 'OUT="$(git -C src stash 2>&1)"; echo "$OUT"'),
        (2, "guard_readonly.py", "R=\"$(sed -i '' s/a/b/ src/a.js)\""), (2, "guard_readonly.py", 'echo "$(touch src/b)"'),
        (2, "guard_readonly.py", 'echo "`touch src/bt`"'), (2, "guard_readonly.py", "echo x > src/`date +%F`.log"),
        (2, "guard_readonly.py", "echo x > src/$(date +%F).log"), (0, "guard_readonly.py", "echo x > qa/evidence/r1/$(date +%s).txt"),
        (0, "guard_readonly.py", 'SHA="$(git -C src rev-parse HEAD)"; echo "$SHA" > qa/sha.txt'),
        (0, "guard_readonly.py", "git commit -m \"$(cat <<'EOF'\nfix: a (b)\nEOF\n)\""), (0, "guard_readonly.py", 'rm -rf "$TMPX"'),
        (2, "guard_evidence.py", 'echo "$(cp qa/evidence/r1/TC-A-001/01.png /tmp/x)"'),
        (2, "guard_evidence.py", "cat qa/evidence/r1/TC-A-001/01.png > /tmp/$(date +%s).png"),
        (2, "guard_evidence.py", "cat qa/evidence/r1/TC-A-001/01.png > /tmp/`date +%s`.png"),
        (2, "guard_evidence.py", "adb exec-out screencap -p > ~/Desktop/s-$(date +%s).png"),
        (0, "guard_evidence.py", "adb exec-out screencap -p > qa/evidence/r1/TC-A-001/s-$(date +%s).png"),
        (2, "guard_evidence.py", 'echo "$(cat qa/evidence/r1/TC-A-001/01.png)" > /tmp/o'),
        (2, "guard_evidence.py", "cat <(cat qa/evidence/r1/TC-A-001/01.png) > /tmp/o"),
        (0, "guard_evidence.py", "wc -l < qa/evidence/r1/TC-A-001/log.txt > /tmp/n"),
        (0, "guard_evidence.py", "curl -s https://x > qa/evidence/r1/TC-A-001/$(date +%s).json"),
        (2, "guard_readonly.py", 'cd src && npm test > "test-$(date +%s).log"'), (2, "guard_readonly.py", "cd src && touch a$(date)"),
        (2, "guard_readonly.py", 'cd src && npm test 2>&1 | tee "run-$(date +%s).log"'),
        (0, "guard_readonly.py", 'cd qa && echo x > "out-$(date)"'), (0, "guard_readonly.py", 'mkdir -p "$D" "$D/sub"'),
        (0, "guard_readonly.py", 'cd src && echo "$((1>0))"'),
    ]
    wrong = [f"{g} `{c}` → {hook(proj, g, 'Bash', {'command': c})} (cần {e_})" for e_, g, c in CASES5
             if hook(proj, g, "Bash", {"command": c}) != e_]
    check(not wrong, "tạo nhánh, subshell ( cd … ), `<` đầu vào, cờ dài --file=/--target-directory= xử lý đúng", "\n".join(wrong))
    (proj / "src/.git").mkdir()
    wrong = [c for c in ("git pull --rebase", "git stash", "git checkout main") if hook(proj, "guard_readonly.py", "Bash", {"command": c}) != 0]
    wrong += [c for c in ("git -C src reset --hard",) if hook(proj, "guard_readonly.py", "Bash", {"command": c}) != 2]
    check(not wrong, "vùng chỉ đọc là repo git riêng lồng bên trong: lệnh git của repo ngoài đi qua, lệnh vào chính nó vẫn chặn",
          ", ".join(wrong))
    (proj / "src/.git").rmdir()
    ph = proj / "qa/testcases/xss.md"
    ph.write_text(tc1.replace("TC-DK-001", "TC-XSS-001").replace("Ô email nhận giá trị",
                                                                 "Nhập <svg onload=alert(1)> và <img src=x onerror=alert(1)> — hiện nguyên văn"))
    r = qa(proj, "tc", "xss")
    check("chỗ trống" not in r.stdout, "payload XSS dạng thẻ HTML không bị báo nhầm là chỗ trống", r.stdout)
    ph.unlink()
    ids_all = [t for t in qa(proj, "select", "all").stdout.split("\n")[1:] if t.startswith("TC-")]
    ra = mkrun([(t, "PASS", "") for t in ids_all], good, name="2099-06-01-full")
    lg = proj / "qa/runs" / ra / "RUNLOG.md"
    txt = lg.read_text()
    for t in ids_all:
        txt = txt.replace(f"| {t} | PASS", f"| {t.lower()} | PASS")
    lg.write_text(txt)
    r = qa(proj, "release", ra)
    check("chưa có kết quả 0" in r.stdout, "release nhận ID TC viết thường trong RUNLOG", r.stdout)
    r = qa(proj, "trace")
    check(f"PASS {len(ids_all)}" in r.stdout, "trace nhận ID TC viết thường", r.stdout)
    shutil.rmtree(proj / "qa/runs" / ra, ignore_errors=True)
    # installer: không gỡ quyền người dùng tự có, không thêm lại thứ người dùng đã xoá, không ghi đè hook đã chỉnh
    ip = tmp / "inst5"; (ip / ".claude").mkdir(parents=True)
    (ip / ".claude/settings.local.json").write_text(json.dumps({"permissions": {"allow": ["mcp__browser"]}}))
    run([sys.executable, str(REPO / "install.py"), str(ip)], tmp)
    run([sys.executable, str(REPO / "install.py"), str(ip), "--update", "--settings-local"], tmp)
    run([sys.executable, str(REPO / "install.py"), str(ip), "--update", "--settings-shared"], tmp)
    loc = json.loads((ip / ".claude/settings.local.json").read_text())
    check("mcp__browser" in loc["permissions"]["allow"], "chuyển settings qua lại không gỡ quyền người dùng tự có từ trước", json.dumps(loc))
    sp = ip / ".claude/settings.json"
    st = json.loads(sp.read_text())
    st["permissions"]["ask"].remove("Bash(psql:*)")
    for e in st["hooks"]["PreToolUse"]:
        if "guard_evidence" in json.dumps(e):
            e["hooks"][0]["timeout"] = 30
        if "guard_readonly" in json.dumps(e):
            e["hooks"] = []
    st["hooks"]["PreToolUse"] = [e for e in st["hooks"]["PreToolUse"] if e["hooks"]]
    sp.write_text(json.dumps(st))
    r = run([sys.executable, str(REPO / "install.py"), str(ip), "--update"], tmp)
    st = json.loads(sp.read_text())
    ev_h = [h for e in st["hooks"]["PreToolUse"] for h in e["hooks"] if "guard_evidence" in json.dumps(h)]
    ro_h = [h for e in st["hooks"]["PreToolUse"] for h in e["hooks"] if "guard_readonly" in json.dumps(h)]
    run([sys.executable, str(REPO / "install.py"), str(ip), "--update"], tmp)
    st2 = json.loads(sp.read_text())
    check("Bash(psql:*)" not in st2["permissions"]["ask"], "quyền người dùng đã xoá không quay lại ở lần --update thứ hai", json.dumps(st2))
    check("Bash(psql:*)" not in st["permissions"]["ask"] and len(ev_h) == 1 and ev_h[0].get("timeout") == 30 and not ro_h
          and "đã được chỉnh tay" in r.stdout and "đã gỡ hook" in r.stdout,
          "--update không thêm lại quyền/hook người dùng đã xoá, giữ hook đã chỉnh tay", r.stdout + json.dumps(st))
    # hook đã giống bản kit mới nhưng manifest còn băm cũ (kit đổi matcher, dự án được vá theo) → không báo "chỉnh tay"
    ip6 = tmp / "inst6"
    run([sys.executable, str(REPO / "install.py"), str(ip6)], tmp)
    mp = ip6 / ".claude/qa-agent.json"
    man = json.loads(mp.read_text(encoding="utf-8"))
    man["settings"]["hooks"]["guard_readonly"] = "0" * 16
    mp.write_text(json.dumps(man, ensure_ascii=False), encoding="utf-8")
    r = run([sys.executable, str(REPO / "install.py"), str(ip6), "--update"], tmp)
    man = json.loads(mp.read_text(encoding="utf-8"))
    st = json.loads((ip6 / ".claude/settings.json").read_text(encoding="utf-8"))
    ro_h = [h for e in st["hooks"]["PreToolUse"] for h in e["hooks"] if "guard_readonly" in json.dumps(h)]
    check("đã được chỉnh tay" not in r.stdout and len(ro_h) == 1 and man["settings"]["hooks"]["guard_readonly"] != "0" * 16,
          "--update: hook đã giống bản kit mới không bị coi là chỉnh tay, manifest được làm mới", r.stdout + json.dumps(man["settings"]))

    print("\n[15] quan điểm test · bám nguồn · xuất/nhập CSV · bài học · hook đầu phiên/sửa lưng")
    vp = tmp / "vp-proj"
    (vp / "docs").mkdir(parents=True)
    (vp / "docs/prd.md").write_text("# PRD\n\n## 2. Đăng ký\n\nMật khẩu phải có **ít nhất 8 ký tự**.\nEmail đã dùng thì hệ thống báo \u201cEmail đã tồn tại\u201d.\n")
    r = run([sys.executable, str(REPO / "install.py"), str(vp)], tmp)
    check(r.returncode == 0, "cài vào dự án thứ hai", r.stderr + r.stdout)
    st = json.loads((vp / ".claude/settings.json").read_text())
    check("hook_session.py" in json.dumps(st["hooks"].get("SessionStart")) and "hook_prompt.py" in json.dumps(st["hooks"].get("UserPromptSubmit")),
          "settings.json có hook SessionStart + UserPromptSubmit", json.dumps(st["hooks"]))
    run([sys.executable, str(REPO / "install.py"), str(vp), "--update"], tmp)
    st = json.loads((vp / ".claude/settings.json").read_text())
    n = sum(1 for ev in st["hooks"].values() for e in ev for h in e["hooks"] if "qa-scripts/" in json.dumps(h))
    check(n == 4, "--update không nhân đôi hook (4 hook qa)", str(n))
    check((vp / "qa/viewpoints/_TEMPLATE.md").exists(), "có khuôn qa/viewpoints/_TEMPLATE.md")
    q = lambda *a: run([sys.executable, ".claude/qa-scripts/qa_check.py", *a], vp, {"CLAUDE_PROJECT_DIR": str(vp)})
    an = vp / "qa/ANALYSIS.md"
    base_an = an.read_text()
    row_ok = "| REQ-DK-1 | Đăng ký | Mật khẩu ≥ 8 ký tự | web | docs/prd.md §2 | Mật khẩu phải có ít nhất 8 ký tự |"
    row_bad = "| REQ-DK-2 | Đăng ký | Email trùng bị từ chối | web | docs/prd.md §2 | Email trùng sẽ bị khoá tài khoản |"
    row_url = "| REQ-DK-3 | Đăng ký | Có captcha | web | https://wiki.example.com/prd | Có captcha |"
    row_none = "| REQ-DK-4 | Đăng ký | Có OTP | web | | |"
    an.write_text(base_an.replace("| | | | | | |", "\n".join([row_ok, row_bad, row_url, row_none]), 1))
    r = q("src", "--list")
    check(r.returncode == 1 and "REQ-DK-2: không tìm thấy" in r.stdout and "REQ-DK-4: cột Nguồn trống" in r.stdout
          and "REQ-DK-1" not in r.stdout.split("✗")[1:].__str__(), "src: bắt trích dẫn sai + nguồn trống, trích đúng (bỏ ** markdown) thì qua", r.stdout)
    check("wiki.example.com" in r.stdout and "qa-source-check" in r.stdout, "src --list: nguồn URL máy không mở được → giao qa-source-check", r.stdout)
    an.write_text(base_an.replace("| | | | | | |", row_ok + "\n| REQ-DK-2 | Đăng ký | Email trùng | web | docs/prd.md §2 | Email đã dùng thì hệ thống báo \"Email đã tồn tại\" |", 1))
    check(q("src").returncode == 0, "src: nháy cong trong tài liệu khớp nháy thẳng trong trích dẫn", q("src").stdout)
    vpf = vp / "qa/viewpoints/dang-ky.md"
    head = "- Duyệt bởi: \n- Ngày duyệt: \n\n| VP | REQ | Hạng mục | Quan điểm test | Kiểu | Kỹ thuật dự kiến | Mức | Nguồn | Trích nguyên văn | Trạng thái |\n|---|---|---|---|---|---|---|---|---|---|\n"
    v1 = "| VP-DK-001 | REQ-DK-1 | Mật khẩu | Mật khẩu 8 ký tự được chấp nhận | normal | giá trị biên | R1 | docs/prd.md §2 | Mật khẩu phải có ít nhất 8 ký tự | {st} |\n"
    v2 = "| VP-DK-002 | REQ-DK-1 | Mật khẩu | Mật khẩu 7 ký tự bị từ chối | abnormal | giá trị biên | R1 | docs/prd.md §2 | Mật khẩu phải có … 8 ký tự | {st} |\n"
    v3 = "| VP-DK-003 | REQ-DK-2 | Email | Email trùng bị báo lỗi | abnormal | phân vùng | R2 | docs/prd.md §2 | Email trùng thì khoá | nháp |\n"
    v4 = "| VP-DK-004 | REQ-DK-2 | Email | Email có khoảng trắng đầu/cuối được cắt | normal | checklist | R2 | ngoài đặc tả — form-input 1.4 | | {o} |\n"
    vpf.write_text("# Quan điểm test — dang-ky\n\n" + head + v1.format(st="nháp") + v2.format(st="nháp") + v3 + v4.format(o="duyệt"))
    r = q("vp")
    check(r.returncode == 1 and "VP-DK-003: không tìm thấy" in r.stdout, "vp: trích dẫn không có trong đặc tả → lỗi", r.stdout)
    check("VP-DK-004: quan điểm ngoài đặc tả đã `duyệt` nhưng không trỏ dòng DECISIONS" in r.stdout, "vp: ngoài đặc tả tự `duyệt` không có DECISIONS → lỗi", r.stdout)
    check("VP-DK-001" not in r.stdout and "VP-DK-002:" not in r.stdout, "vp: trích có `…` bỏ đoạn giữa vẫn khớp", r.stdout)
    vpf.write_text("# Quan điểm test — dang-ky\n\n" + head.replace("Duyệt bởi: ", "Duyệt bởi: QC") + v1.format(st="duyệt") + v2.format(st="nháp")
                   + v3.replace("Email trùng thì khoá", "Email đã dùng thì hệ thống báo") + v4.format(o="duyệt (DECISIONS #2)"))
    r = q("vp")
    check(r.returncode == 0, "vp: bộ quan điểm sạch khi trích đúng và ngoài đặc tả có DECISIONS", r.stdout)
    tcd = vp / "qa/testcases"
    tc_t = "## TC-DK-00{n} — {t}\n- REQ: REQ-DK-1\n{vp}- Target: web\n- Loại: biên\n- Kiểu: {k}\n- Mức: R1\n- Kỹ thuật: giá trị biên\n- Nguồn: {src}\n- Bước:\n  1. Nhập mật khẩu\n- Kỳ vọng:\n  1. Thấy thông báo \"x\"\n- Bằng chứng cần: ảnh\n\n"
    (tcd / "dang-ky.md").write_text(tc_t.format(n=1, t="8 ký tự", vp="- VP: VP-DK-001\n", k="normal", src="REQ-DK-1")
                                    + tc_t.format(n=2, t="7 ký tự", vp="- VP: VP-DK-002\n", k="abnormal", src="REQ-DK-1")
                                    + tc_t.format(n=3, t="không VP", vp="", k="normal", src="REQ-DK-1")
                                    + tc_t.format(n=4, t="tái hiện bug", vp="", k="abnormal", src="BUG-001"))
    r = q("tc")
    check("TC-DK-002: VP-DK-002 chưa `duyệt`" in r.stdout, "tc: TC trỏ quan điểm chưa duyệt → lỗi", r.stdout)
    check("TC-DK-003: chưa trỏ quan điểm" in r.stdout and "TC-DK-004: chưa trỏ" not in r.stdout,
          "tc: TC không có VP bị nhắc, TC tái hiện bug được miễn", r.stdout)
    check("TC-DK-003: chưa trỏ quan điểm" in q("tc", "--strict").stdout.split("⚠")[0], "tc --strict: thiếu VP là lỗi", q("tc", "--strict").stdout)
    r = q("select", "all")
    check("TC-DK-002" not in r.stdout and "TC-DK-001" in r.stdout, "select: bỏ TC trỏ quan điểm chưa duyệt khỏi run", r.stdout + r.stderr)
    vp_mis = vpf.read_text() + "| VP-DK-005 | REQ-DK-1 | Mật khẩu | Gọi thẳng API bỏ qua kiểm độ dài | abnormal | ngoài đặc tả — bug-patterns #1 | R1 | docs/prd.md §2 | Mật khẩu phải có ít nhất 8 ký tự | nháp |\n"
    vpf.write_text(vp_mis)
    r = q("vp")
    check("VP-DK-005: có chữ `ngoài đặc tả` nhưng không ở cột Nguồn" in r.stdout, "vp: `ngoài đặc tả` ghi nhầm cột vẫn bị bắt (lỗi thấy khi chạy thật)", r.stdout)
    vpf.write_text(vp_mis.rsplit("| VP-DK-005", 1)[0])
    r = q("trace")
    check("Quan điểm (duyệt/tổng)" in r.stdout and "| VP-DK-001 | REQ-DK-1 | normal | duyệt | đặc tả | TC-DK-001 |" in r.stdout,
          "trace: REQ → quan điểm → TC", r.stdout)
    r = q("export", "tc", "--out", "qa/export/tc.csv")
    raw = (vp / "qa/export/tc.csv").read_bytes()
    check(r.returncode == 0 and raw.startswith(b"\xef\xbb\xbf") and "VP-DK-001" in raw.decode("utf-8-sig"), "export tc: CSV UTF-8 BOM cho Excel", r.stdout)
    csv_in = vp / "qa/export/nhap.csv"
    csv_in.write_text("Mã TC;Tên TC;REQ;VP;Target;Kiểu;Steps;Expected result\n"
                      "TC-DN-001;Đăng nhập đúng;REQ-DK-1;VP-DK-001;web;normal;\"1. Mở trang\n2. Bấm đăng nhập\";\"1. Thấy form\n2. Vào trang chủ\"\n"
                      "DN1;Mã sai;REQ-DK-1;;web;normal;x;y\n", encoding="utf-8-sig")
    r = q("import", "tc", str(csv_in), "--feature", "dang-nhap")
    body = (tcd / "dang-nhap.md").read_text() if (tcd / "dang-nhap.md").exists() else ""
    check("## TC-DN-001 — Đăng nhập đúng" in body and "  2. Bấm đăng nhập" in body and "  2. Vào trang chủ" in body
          and "- Loại: \n" in body, "import tc: CSV `;` + tên cột kiểu Excel → khuôn TC, trường trống giữ trống", r.stdout + body)
    check("DN1" in r.stdout and "không tự đặt mã" in r.stdout and "TC-DN-002" not in body, "import tc: mã sai khuôn bị báo, không tự đặt mã", r.stdout)
    r = q("export", "vp", "--out", "qa/export/vp.csv")
    check(r.returncode == 0 and "Trích nguyên văn" in (vp / "qa/export/vp.csv").read_text(encoding="utf-8-sig"), "export vp", r.stdout)
    les = vp / "qa/LESSONS.md"
    les.write_text(les.read_text().rstrip("\n") + "\n| 2026-09-01 | sự cố | Staging hết phiên sau 30 phút — đăng nhập lại trước mỗi nhóm | run 1 | mới | web |\n"
                   "| 2026-09-02 | cách làm | Không tự đặt ngưỡng hiệu năng | lời người dùng | đã áp | |\n"
                   "| 2026-09-03 | lỗi | Lỗi cũ đã đưa vào kho chung | BUG-001 | đã nâng | api |\n"
                   "| 2026-09-04 | lỗi | Chỉ đúng cho mobile | BUG-002 | mới | mobile |\n")
    r = q("lessons", "--for", "web")
    check("Staging hết phiên" in r.stdout and "Không tự đặt ngưỡng" in r.stdout and "mobile" not in r.stdout and "kho chung" not in r.stdout,
          "lessons --for: lọc theo phạm vi áp (trống = chung), bỏ dòng đã nâng", r.stdout)
    hs = run([sys.executable, str(vp / ".claude/qa-scripts/hook_session.py")], vp, {"CLAUDE_PROJECT_DIR": str(vp)}, "{}")
    check(hs.returncode == 0 and "Staging hết phiên" in hs.stdout and "trích NGUYÊN VĂN" in hs.stdout and "kho chung" not in hs.stdout,
          "hook_session: nạp luật + bài học đang hiệu lực đầu phiên", hs.stdout + hs.stderr)
    hp = lambda text: run([sys.executable, str(vp / ".claude/qa-scripts/hook_prompt.py")], vp, {"CLAUDE_PROJECT_DIR": str(vp)},
                          json.dumps({"prompt": text}))
    check("LESSONS.md" in hp("Lần sau đừng tự đoán kỳ vọng nhé").stdout, "hook_prompt: câu sửa lưng → nhắc ghi bài học")
    check(hp("chạy smoke trên staging giúp").stdout.strip() == "", "hook_prompt: tin nhắn thường → im lặng")
    check(hp("viết TC: tên hiển thị không bao giờ được trống, luôn luôn cắt khoảng trắng").stdout.strip() == "",
          "hook_prompt: mô tả yêu cầu có 'không bao giờ'/'luôn luôn' → không nhắc nhầm")
    check("phép kiểm bằng máy" in hp("đã bảo rồi, sao lại quên ghi ngày").stdout, "hook_prompt: nhắc lại luật → nhắc đề xuất máy kiểm")
    for bad_in in ("[]", '"chuỗi"', "42", "null"):
        r = subprocess.run([sys.executable, str(vp / ".claude/qa-scripts/hook_prompt.py")], cwd=vp, input=bad_in.encode(),
                           capture_output=True, env={**os.environ, "CLAUDE_PROJECT_DIR": str(vp)})
        check(r.returncode == 0 and not r.stderr.strip(), f"hook_prompt: JSON không phải object ({bad_in}) → im lặng, không traceback",
              r.stderr.decode("utf-8", "replace"))
    # nhắc bàn giao theo độ dài ngữ cảnh (đọc đuôi log phiên)
    tlog = vp / "phien.jsonl"
    use = lambda n: json.dumps({"type": "assistant", "message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": n - 5}}})
    hpt = lambda: run([sys.executable, str(vp / ".claude/qa-scripts/hook_prompt.py")], vp, {"CLAUDE_PROJECT_DIR": str(vp)},
                      json.dumps({"prompt": "chạy tiếp", "transcript_path": str(tlog)}))
    check("Ngưỡng bàn giao (token)" in (vp / "qa/QA.md").read_text(), "mẫu QA.md có dòng `Ngưỡng bàn giao (token)`", "")
    tlog.write_text(use(50000) + "\n" + "x" * 300000 + "\n" + use(200000) + "\n{\"type\": \"user\"}\n")
    r = hpt()
    check(r.returncode == 0 and "~200 nghìn token" in r.stdout and "/clear" in r.stdout,
          "hook_prompt: ngữ cảnh lượt gần nhất ≥ ngưỡng → nhắc bàn giao + /clear (đọc đuôi log, bỏ dòng không có usage)", r.stdout + r.stderr)
    tlog.write_text(use(200000) + "\n" + use(50000) + "\n")
    check(hpt().stdout.strip() == "", "hook_prompt: lượt gần nhất dưới ngưỡng → im lặng", "")
    tlog.write_text("{hỏng\n" + "\x00" * 100)
    r = hpt()
    check(r.returncode == 0 and r.stdout.strip() == "", "hook_prompt: log hỏng → im lặng, không lỗi", r.stdout + r.stderr)
    tlog.unlink()
    check(hpt().stdout.strip() == "", "hook_prompt: không có log → im lặng", "")
    tlog.write_text(use(200000) + "\n")
    qa_txt = (vp / "qa/QA.md").read_text()
    (vp / "qa/QA.md").write_text(qa_txt.replace("- Ngưỡng bàn giao (token): 150000", "- Ngưỡng bàn giao (token): 0", 1))
    check(hpt().stdout.strip() == "", "hook_prompt: ngưỡng 0 = tắt nhắc bàn giao", "")
    (vp / "qa/QA.md").write_text(qa_txt.replace("- Ngưỡng bàn giao (token): 150000", "- Ngưỡng bàn giao (token): 300.000", 1))
    check(hpt().stdout.strip() == "", "hook_prompt: ngưỡng dự án tự khai (có dấu chấm nghìn) được dùng thay mặc định", "")
    (vp / "qa/QA.md").write_text(qa_txt.replace("- Ngưỡng bàn giao (token): 150000", "- Ngưỡng bàn giao (token): 250k", 1))
    check(hpt().stdout.strip() == "", "hook_prompt: ngưỡng viết `250k` hiểu là 250000", "")
    (vp / "qa/QA.md").write_text(qa_txt.replace("- Ngưỡng bàn giao (token): 150000", "- Ngưỡng bàn giao (token): 0 (tắt)", 1))
    check(hpt().stdout.strip() == "", "hook_prompt: `0 (tắt)` vẫn là tắt", "")
    for v, want, why in (("tắt", False, "`tắt` = tắt"), ("1 triệu", False, "`1 triệu` = 1000000"),
                         ("300 ngàn", False, "`300 ngàn` = 300000"), ("300 nghìn", False, "`300 nghìn` = 300000"),
                         ("1,5k", True, "`1,5k` (quá nhỏ, ghi nhầm) → dùng mặc định 150000, không nhắc ở mọi tin")):
        (vp / "qa/QA.md").write_text(qa_txt.replace("- Ngưỡng bàn giao (token): 150000", f"- Ngưỡng bàn giao (token): {v}", 1))
        check(("~200 nghìn" in hpt().stdout) == want, f"hook_prompt: ngưỡng {why}", "")
    (vp / "qa/QA.md").write_text(qa_txt)
    tlog.write_text(use(200000) + "\n" + json.dumps({"type": "system", "subtype": "compact_boundary"}) + "\n")
    check(hpt().stdout.strip() == "", "hook_prompt: vừa nén ngữ cảnh → usage cũ hết hiệu lực, không nhắc thừa", "")
    side = json.dumps({"type": "assistant", "isSidechain": True, "message": {"usage": {"input_tokens": 400000}}})
    tlog.write_text(use(200000) + "\n" + side + "\n")
    check("~200 nghìn" in hpt().stdout, "hook_prompt: bỏ dòng usage của subagent (isSidechain)", "")
    tlog.write_text(use(200000) + "\n" + json.dumps({"type": "user", "x": "y" * 400000}) + "\n")
    check("~200 nghìn" in hpt().stdout, "hook_prompt: dòng usage cách cuối log > 256 KB → nới cửa sổ đọc vẫn thấy", "")
    tlog.write_text(use(200000) + "\n")
    les_tmp = (vp / "qa/LESSONS.md").read_text()
    (vp / "qa/LESSONS.md").unlink()
    check("~200 nghìn" in hpt().stdout, "hook_prompt: dự án chưa có LESSONS.md vẫn được nhắc bàn giao", "")
    (vp / "qa/LESSONS.md").write_text(les_tmp)
    (vp / "qa/QA.md").write_text(qa_txt)
    tlog.unlink()
    r = q("lessons", "--like", "Staging hết phiên sau 30 phút, đăng nhập lại trước mỗi nhóm")
    check("Staging hết phiên" in r.stdout and "chưa có máy chặn" in r.stdout,
          "lessons --like: bài giống chưa có máy chặn → gợi ý đề xuất phép kiểm", r.stdout)
    # bài đã có máy chặn: không nạp đầu phiên, vẫn có trong lessons --for; bài quá dài → nhắc
    les_keep = les.read_text()
    les.write_text(les_keep.rstrip("\n") + "\n| 2026-09-07 | cách làm | **Ngày theo kế hoạch** — đã có lệnh check chặn | x | "
                   "đã áp (máy chặn: check) | web |\n| 2026-09-08 | cách làm | **Bài gộp** " + "luật chồng luật " * 120 + "| x | mới | |\n")
    hs = run([sys.executable, str(vp / ".claude/qa-scripts/hook_session.py")], vp, {"CLAUDE_PROJECT_DIR": str(vp)}, "{}")
    check("Ngày theo kế hoạch" not in hs.stdout and "Ngày theo kế hoạch" in q("lessons", "--for", "web").stdout,
          "bài `đã áp (máy chặn: …)` không nạp đầu phiên, vẫn có trong lessons --for", hs.stdout)
    r = q("lessons", "--like", "Ngày theo kế hoạch đã có lệnh check chặn")
    check("Ngày theo kế hoạch" in r.stdout and "chưa có máy chặn" not in r.stdout,
          "lessons --like: bài đã có máy chặn → không gợi ý đề xuất phép kiểm nữa", r.stdout)
    check("bài học dài > 1500 ký tự (2026-09-08)" in q("status").stdout, "status: bài học quá dài (gộp nhiều lần) → nhắc chuyển luật vào quy trình", "")
    les.write_text(les_keep.rstrip("\n") + "\n| 2026-09-09 | cách làm | **Bài máy chặn dài** " + "luật chồng luật " * 120
                   + "| x | đã áp (máy chặn: check) | web |\n")
    check("bài học dài > 1500 ký tự (2026-09-09)" in q("status").stdout,
          "status: bài `máy chặn` quá dài vẫn bị nhắc (vẫn gửi tester qua lessons --for)", "")
    les.write_text(les_keep.rstrip("\n") + "".join(f"\n| 2026-09-{d:02d} | cách làm | Bài máy chặn {d} " + "chữ dài " * 90
                                                   + "| x | đã áp (máy chặn: check) | web |" for d in range(1, 28)) * 3 + "\n")
    r = q("status")
    check("chưa mở đầu bằng **tiêu đề**" not in r.stdout and "KB mỗi phiên" not in r.stdout,
          "status: bài `máy chặn` (không nạp đầu phiên) không bị tính vào cảnh báo bài dài / dung lượng nạp", r.stdout)
    check("bài học đang hiệu lực (đầu phiên" not in q("lessons").stdout, "lessons: bài `máy chặn` không tính vào cảnh báo quá nhiều bài", "")
    les.write_text(les_keep.rstrip("\n") + "\n| 2026-09-09 | cách làm | **Xuất báo cáo tháng** — mở file xuất kiểm số trang | x | "
                   "mới (chưa có máy chặn) | |\n| 2026-09-10 | cách làm | **Kiểm ngày lịch** — chạy lệnh kiểm ngày trước khi ghi | x | "
                   "đã áp (lệnh kiểm: check_ngay.py) | |\n")
    r = q("lessons", "--like", "Xuất báo cáo tháng mở file xuất kiểm số trang")
    check("chưa có máy chặn — nếu là nhắc lại" in r.stdout, "lessons --like: trạng thái `mới (chưa có máy chặn)` không bị hiểu là đã có máy chặn", r.stdout)
    r = q("lessons", "--like", "Kiểm ngày lịch chạy lệnh kiểm ngày trước khi ghi")
    check("đã có lệnh kiểm tay" in r.stdout, "lessons --like: bài `đã áp (lệnh kiểm: …)` → gợi ý cho chạy tự động", r.stdout)
    for g in ("mọi việc", "mọi công đoạn", "chung", "tất cả", "toàn dự án"):
        les.write_text(les_keep.rstrip("\n") + f"\n| 2026-09-11 | cách làm | **Bài chung {g}** — x | x | mới | {g} |\n")
        check(f"Bài chung {g}" in q("lessons", "--for", "báo cáo").stdout, f"lessons --for: phạm vi `{g}` là bài chung (luôn lấy)", "")
    check("# bài học áp cho hoá đơn:" in q("lessons", "--for", "hoá đơn").stdout
          and "# quyết định khớp hoá đơn:" in q("decisions", "--for", "hoá đơn").stdout,
          "lessons / decisions --for: tiêu đề in đúng từ khoá người dùng gõ (không đổi kiểu dấu)", "")
    les.write_text(les_keep)
    # bugs --for: tra BUGS.md thay cho đọc cả file
    bugs_md = vp / "qa/BUGS.md"
    bugs_keep = bugs_md.read_text()
    bugs_md.write_text(bugs_keep.rstrip("\n") + "\n\n## BUG-007 — Lưu đơn hàng mất ghi chú khi sửa số lượng\n- Trạng thái: mở\n- Bước: …\n"
                       "\n## BUG-008 — In hoá đơn trống khi không có dòng chi tiết\n- Trạng thái: đóng\n")
    r = q("bugs", "--for", "ghi chú", "đơn hàng")
    check("BUG-007" in r.stdout and "· mở" in r.stdout and "BUG-008" not in r.stdout and "BUG-001" not in r.stdout,
          "bugs --for: khớp mọi từ khoá, in tiêu đề + trạng thái, bỏ khối khuôn mẫu", r.stdout)
    r = q("bugs", "8", "--full")
    check("BUG-008" in r.stdout and "Trạng thái: đóng" in r.stdout and "BUG-007" not in r.stdout, "bugs <mã> --full: in cả khối", r.stdout)
    bugs_md.write_text(bugs_keep.rstrip("\n") + "\n\n## BUG-009 — <script> trong ô tên chạy khi xem danh sách\n- Trạng thái: mở\n"
                       "\n<!--\n## BUG-010 — bug nháp trong comment\n- Trạng thái: mở\n-->\n"
                       "\n## BUG-011 — Bug đã đóng\n- Trạng thái: đóng\n"
                       "\n## BUG-012 — Ô tên chạy mã khi nhập - <script>\n- Trạng thái: mở\n"
                       "\n## BUG-013 — Xuất hoá đơn sai tổng\n- Trạng thái: mở\n")
    r = q("bugs", "--for", "script")
    check("BUG-009" in r.stdout and "BUG-012" in r.stdout, "bugs: tiêu đề chứa `<script>` (đầu hay cuối) không bị coi là khối khuôn", r.stdout)
    check("BUG-013" in q("bugs", "--for", "hóa đơn").stdout, "bugs --for: `hóa đơn` (dấu kiểu mới) khớp bug ghi `hoá đơn`", "")
    r = q("bugs")
    check("BUG-009" in r.stdout and "BUG-010" not in r.stdout and "BUG-011" not in r.stdout and "đang mở" in r.stdout,
          "bugs (không tham số): đủ bug đang mở, bỏ bug trong comment và bug đã đóng", r.stdout)
    bugs_md.write_text(bugs_keep)
    # xem: chỉ liệt kê ảnh mới / đã đổi so với sổ xem ảnh
    ev = vp / "ev-xem"
    ev.mkdir()
    (ev / "a.png").write_bytes(b"anh-a")
    (ev / "b.png").write_bytes(b"anh-b")
    ha = hashlib.sha1(b"anh-a").hexdigest()[:10]
    hb_old = hashlib.sha1(b"anh-b-cu").hexdigest()[:10]
    (ev / "_xem.md").write_text(f"- `a.png` · {ha} · đúng · ok\n- `b.png` · {hb_old} · sai · lệch\n")
    (ev / "c.png").write_bytes(b"anh-c")
    r = q("xem", str(ev))
    check("chưa đổi (khỏi mở lại, giữ nhận xét trong sổ): 1" in r.stdout and "- ĐỔI `b.png`" in r.stdout and "- MỚI `c.png`" in r.stdout
          and "`a.png`" not in r.stdout, "xem: ảnh chưa đổi khỏi mở lại; ảnh đổi hash / ảnh mới được liệt kê", r.stdout)
    hc = hashlib.sha1(b"anh-c").hexdigest()[:10]
    (ev / "_xem.md").write_text(f"- `a.png` · {ha} · đúng · ok\n- `c.png` · {hc} · sai · lệch màu\n")
    (ev / "b.png").unlink()
    (ev / "resp.json").write_text("{}")
    r = q("xem", str(ev))
    check("- SAI `c.png`" in r.stdout and "- MỚI `resp.json`" in r.stdout and "`a.png`" not in r.stdout,
          "xem: ca sổ ghi `sai` luôn mở lại; bằng chứng không phải ảnh cũng được liệt kê", r.stdout)
    hr = hashlib.sha1(b"{}").hexdigest()[:10]
    (ev / "sub").mkdir()
    (ev / "sub" / "d.png").write_bytes(b"anh-d")
    hd = hashlib.sha1(b"anh-d").hexdigest()[:10]
    (ev / "_xem.md").write_text(f"- `a.png` · {ha} · Sai · lệch\n- `c.png` · {hc} · NG\n- `resp.json` · {hr} · ?\n"
                                f"- `sub\\d.png` · {hd} · đúng\n- `mat.png` · {ha} · đúng\n")
    r = q("xem", str(ev))
    check("- SAI `a.png`" in r.stdout and "- SAI `c.png`" in r.stdout and "- SAI `resp.json`" in r.stdout,
          "xem: sổ ghi `Sai` / `NG` / không rõ → luôn mở lại", r.stdout)
    check("sub/d.png" not in r.stdout and "- MẤT `mat.png`" in r.stdout,
          "xem: đường dẫn `\\` trong sổ vẫn khớp; file có trong sổ mà đã mất → báo MẤT", r.stdout)
    (ev / "_xem.md").write_text(f"- `a.png` · {ha} · sai · lệch\n- `a.png` · {ha} · đúng · đã sửa mô tả\n"
                                f"- `c.png` · {hc} — ĐÚNG — khớp\n- `resp.json` · {hr} · ok\n- `sub/d.png` · {hd} · đúng\n")
    r = q("xem", str(ev))
    check("`a.png`" not in r.stdout and "`c.png`" not in r.stdout and "chưa đổi (khỏi mở lại, giữ nhận xét trong sổ): 4" in r.stdout,
          "xem: dòng sổ cuối của mỗi file thắng (sai rồi đúng → thôi mở lại); `—` làm dấu ngăn được", r.stdout)
    check(q("xem", str(ev), "--so").returncode == 2, "xem: `--so` thiếu đường dẫn → báo cách gọi (không lặng lẽ dùng sổ của người làm)", "")
    lk = ev / "khoa.png"
    lk.write_bytes(b"x" * 64)
    if os.name == "nt":
        import msvcrt
        fh = open(lk, "r+b")
        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 64)
    else:
        os.chmod(lk, 0)
    try:
        blocked = os.name == "nt" or not os.access(lk, os.R_OK)
        r = q("xem", str(ev))
        check(not blocked or ("KHÔNG ĐỌC ĐƯỢC `khoa.png`" in r.stdout and "không đọc được: 1 " in r.stdout),
              "xem: file đang bị khoá → liệt kê KHÔNG ĐỌC ĐƯỢC (mở tay) + đếm ở dòng tổng", r.stdout)
    finally:
        if os.name == "nt":
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 64)
            fh.close()
        else:
            os.chmod(lk, 0o644)
    shutil.rmtree(ev)
    r = run([sys.executable, "-c", "import sys; sys.path.insert(0, '.claude/qa-scripts'); import qa_check as q; "
             "own = q.QA / 'evidence' / 'r-xem' / 'TC-X'; own.mkdir(parents=True); (own / '_xem.md').write_text('x'); "
             "print(q.evidence_ok('qa/evidence/r-xem/TC-X/', 'r-xem', 'TC-X', q.QA / 'runs' / 'r-xem'))"], vp, {"CLAUDE_PROJECT_DIR": str(vp)})
    check("rỗng" in r.stdout, "thư mục TC chỉ có sổ xem ảnh vẫn tính là rỗng (sổ không phải bằng chứng)", r.stdout + r.stderr)
    shutil.rmtree(vp / "qa/evidence/r-xem", ignore_errors=True)
    # tokens: đo log phiên
    lg = vp / "log-phien"
    (lg / "s1" / "subagents").mkdir(parents=True)
    rows = [{"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 90, "output_tokens": 5},
             "content": [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "x.png"}}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "image"}]}]}},
            {"type": "assistant", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 1990, "output_tokens": 5},
             "content": [{"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": "x.png"}}]}},
            {"type": "system", "subtype": "compact_boundary"}]
    (lg / "s1.jsonl").write_text("\n".join(json.dumps(x) for x in rows) + "\n")
    (lg / "s1" / "subagents" / "a.jsonl").write_text(json.dumps(rows[0]) + "\n")
    r = q("tokens", str(lg))
    check(r.returncode == 0 and "lượt trả lời phiên chính: 2" in r.stdout and "lần nén: 1" in r.stdout and "mở lại cùng ảnh trong cùng phiên: 1" in r.stdout
          and "[subagent]" in r.stdout and "Ảnh" in r.stdout, "tokens: đếm lượt, lần nén, mở lại ảnh, tách phiên chính / subagent", r.stdout + r.stderr)
    dup = {"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 1000}, "content": [{"type": "text", "text": "a"}]}}
    (lg / "s2.jsonl").write_text(json.dumps(dup) + "\n" + json.dumps(dup) + "\n" + json.dumps(dup) + "\n")
    r = q("tokens", str(lg))
    check("lượt trả lời phiên chính: 3" in r.stdout, "tokens: nhiều dòng cùng message.id (một lượt chia khối) chỉ tính một lượt", r.stdout)
    (lg / "s2.jsonl").unlink()
    lg2 = vp / "log [1]"
    lg2.mkdir()
    (lg2 / "p.jsonl").write_text("\n".join(json.dumps(x) for x in (
        {"type": "assistant", "timestamp": "2026-01-01T00:00:00Z", "message": {"id": "a", "usage": {"input_tokens": 100}}},
        {"type": "assistant", "timestamp": "2026-02-01T00:00:00Z", "message": {"id": "b", "usage": {"input_tokens": 200}}},
        {"type": "assistant", "timestamp": "2026-02-01T00:00:00Z", "isSidechain": True, "message": {"id": "c", "usage": {"input_tokens": 900000}}},
        {"type": "assistant", "timestamp": "2026-02-01T00:00:00Z", "message": {"id": "d", "usage": {"input_tokens": "abc"}}})) + "\n")
    r = q("tokens", str(lg2))
    check(r.returncode == 0 and "lượt trả lời phiên chính: 2" in r.stdout and "[subagent]" in r.stdout,
          "tokens: thư mục có `[ ]` đọc được; dòng isSidechain tính vào subagent; usage lạ không làm crash", r.stdout + r.stderr)
    check("lượt trả lời phiên chính: 1" in q("tokens", str(lg2), "--since", "2026-01-15").stdout, "tokens --since: bỏ lượt trước ngày", "")
    rd = lambda i, side=False: {"type": "assistant", "isSidechain": side, "message": {"id": i, "usage": {"input_tokens": 10},
                                "content": [{"type": "tool_use", "id": "t" + i, "name": "Read", "input": {"file_path": "a.png"}}]}}
    (lg2 / "p.jsonl").write_text("\n".join(json.dumps(x) for x in (rd("1"), rd("2", True))) + "\n")
    r = q("tokens", str(lg2))
    check("mở lại cùng ảnh trong cùng phiên: 0" in r.stdout and "mở lại cùng ảnh trong cùng phiên: 1" not in r.stdout,
          "tokens: subagent mở lần đầu ảnh phiên chính đã mở → không tính là mở lại", r.stdout)
    shutil.rmtree(lg2)
    check(q("tokens", str(vp / "khong-co")).returncode == 1, "tokens: không có log → báo, exit 1", "")
    shutil.rmtree(lg)
    # hồ sơ quy trình: dự án không theo TC → status không báo quan điểm / TC / run của kit
    qa_txt = (vp / "qa/QA.md").read_text()
    check("- Hồ sơ quy trình: theo-tc" in qa_txt, "mẫu QA.md có dòng `Hồ sơ quy trình` (mặc định theo-tc)", "")
    r = q("status")
    check("hồ sơ: theo-tc" in r.stdout and "Test case:" in r.stdout, "status: hồ sơ theo-tc → vẫn báo TC / run như cũ", r.stdout)
    (vp / "qa/QA.md").write_text(qa_txt.replace("- Hồ sơ quy trình: theo-tc", "- Hồ sơ quy trình: checklist-khach", 1))
    r = q("status")
    check("Hồ sơ checklist-khach" in r.stdout and "Test case:" not in r.stdout and "Run: chưa có" not in r.stdout,
          "status: hồ sơ checklist-khach → không báo thiếu quan điểm / TC / run của kit", r.stdout)
    (vp / "qa/QA.md").write_text(qa_txt.replace("- Hồ sơ quy trình: theo-tc", "- Hồ sơ quy trình: checklist-khach\t(đội dùng checklist)", 1))
    r = q("status")
    check("hồ sơ: checklist-khach ·" in r.stdout and "Hồ sơ checklist-khach" in r.stdout and "lạ" not in r.stdout,
          "status: hồ sơ có tab / ghi chú sau tên → hiển thị và phân loại cùng một giá trị", r.stdout)
    (vp / "qa/QA.md").write_text(qa_txt.replace("- Hồ sơ quy trình: theo-tc", "- Hồ sơ quy trình: lung-tung", 1))
    check("`Hồ sơ quy trình: lung-tung` lạ" in q("status").stdout, "status: hồ sơ lạ → nhắc", "")
    (vp / "qa/QA.md").write_text(qa_txt)
    # file tạm còn sót
    (vp / "qa/automation").mkdir(exist_ok=True)
    (vp / "qa/automation/tmp-target-1.json").write_text("{}")
    check("1 file tạm còn sót trong qa/ (automation/tmp-target-1.json)" in q("status").stdout, "status: file `tmp-` còn sót → nhắc", "")
    (vp / "qa/automation/tmp-target-1.json").unlink()
    for d in ("qa/automation/node_modules/x", "qa/evidence/r9/TC-1"):
        (vp / d).mkdir(parents=True, exist_ok=True)
        (vp / d / "tmp-cache.tmp").write_text("x")
    check("file tạm còn sót" not in q("status").stdout, "status: không quét file tạm trong node_modules / evidence (nhanh, không báo nhầm)", "")
    shutil.rmtree(vp / "qa/automation/node_modules")
    shutil.rmtree(vp / "qa/evidence/r9")
    # an-toan: luật an toàn dạng máy đọc — danh sách cho phép, khớp chính xác; gần giống quy tắc cấm / hỏi → hỏi
    at = vp / "qa/an-toan.json"
    check(at.is_file() and json.loads(at.read_text(encoding="utf-8"))["quy_tac"], "cài mới có qa/an-toan.json mẫu", "")
    check("an-toan.json" not in q("status").stdout, "an-toan.json mẫu của kit đúng dạng (status không báo)", "")
    check(q("an-toan", "KH", "đo load trang").returncode != 11 and q("an-toan", "KH", "chạy load test").returncode == 11,
          "an-toan mẫu: `load test` cấm, nhưng đo thời gian `load` trang không bị cấm nhầm", "")
    at_keep = at.read_text(encoding="utf-8")

    def at_rules(*rules):
        at.write_text(json.dumps({"quy_tac": [r if isinstance(r, dict) else dict(zip(("doi_tuong", "thao_tac", "muc", "nguon"), r))
                                              for r in rules]}, ensure_ascii=False), encoding="utf-8")

    def at_rc(o, a):
        return q("an-toan", o, a).returncode

    # 1. cơ bản: được chỉ khi trùng đúng; không có quy tắc → hỏi
    at_rules((["MAN-01", "MAN-04"], "in", "được", "#1"), ("MAN-04", "xoá bản ghi QA", "được", "#2"),
             ("*", "xoá dữ liệu có sẵn", "hỏi", "#3"), ("MAN-01", "xem", "được", ["#4", "#5"]))
    r = q("an-toan", "MAN-01", "in")
    check(r.returncode == 0 and r.stdout.startswith("được") and "#1" in r.stdout, "an-toan: quy tắc được (danh sách tên), tên + cụm trùng đúng → exit 0", r.stdout)
    check(at_rc("MAN-02", "in") == 10, "an-toan: tên không có trong quy tắc được → hỏi", "")
    check(at_rc("MAN-01", "IN") == 0 and at_rc("MAN-01", "in.") == 0, "an-toan: bỏ qua hoa thường / dấu câu", "")
    check(at_rc("MAN-01", "in thử") == 10, "an-toan: thao tác không trùng đúng cụm của quy tắc được → hỏi", "")
    check(at_rc("MAN-04", "xoá bản ghi QA") == 0 and at_rc("man-04", "xóa bản ghi QA") == 0 and at_rc("MAN 04", "xoá bản ghi qa") == 0,
          "an-toan: tên / thao tác khác hoa thường, dấu ngăn, kiểu bỏ dấu (xoá / xóa) vẫn trùng", "")
    check(at_rc("MAN-01", "xoá bản ghi QA") == 10, "an-toan: quy tắc tên riêng không áp cho tên khác", "")
    r = q("an-toan", "MAN-01", "xoá dữ liệu có sẵn của khách")
    check(r.returncode == 10 and r.stdout.startswith("hỏi"), "an-toan: cụm hỏi nằm trong thao tác → hỏi", r.stdout)
    r = q("an-toan", "MAN-01", "sửa")
    check(r.returncode == 10 and "chưa có quy tắc" in r.stdout, "an-toan: không có quy tắc → hỏi (exit 10)", r.stdout)
    r = q("an-toan", "MAN-01", "xem")
    check(r.returncode == 0 and "#4, #5" in r.stdout and "['" not in r.stdout, "an-toan: nguồn dạng danh sách in gọn", r.stdout)
    for o, a in (("*", "in"), ("", "in"), ("!!", "in"), ("MAN-01", "*"), ("MAN-01", ""), ("MAN-01", "!!")):
        check(at_rc(o, a) == 10, f"an-toan: đối tượng `{o}` / thao tác `{a}` rỗng hoặc `*` → hỏi", "")
    check(q("an-toan", "MAN-01").returncode == 2, "an-toan: thiếu đối số → exit 2 (không phải 0)", "")
    check(q("an-toan", "MAN-04", "xoá", "bản", "ghi", "QA").returncode == 0, "an-toan: thao tác truyền thành nhiều đối số vẫn ghép đúng", "")
    at_rules(("X", "in", " Được ", "#1"), ("Y", "in", "CẤM", "#2"))
    check(at_rc("X", "in") == 0 and at_rc("Y", "in") == 11 and "an-toan.json" not in q("status").stdout,
          "an-toan: `muc` khác hoa thường / có khoảng trắng vẫn nhận đúng", "")
    at_rules(("X", "gửi mail", "cấm", "#1"), ("X", "gửi email", "được", "#2"))
    check(at_rc("X", "gửi email") == 10, "an-toan: từ ở cuối từ khác (mail ⊂ email) → gần quy tắc cấm → hỏi", "")
    at_rules(("SCR8", "xoá", "cấm", "#1"), ("SCR08", "xoá", "được", "#2"), ("Màn 4", "*", "cấm", "#3"), ("MAN-04", "xem", "được", "#4"),
             ("*", "huỷ", "cấm", "#5"), ("Đơn", "chuyển khoản", "được", "#6"))
    check(at_rc("SCR08", "xoá") == 10 and at_rc("MAN-04", "xem") == 10,
          "an-toan: tên chỉ khác số 0 đầu (SCR8 / SCR08, Màn 4 / MAN-04) → gần quy tắc cấm → hỏi", "")
    check(at_rc("Đơn", "chuyển khoản") == 0, "an-toan: từ 3 ký tự nằm giữa từ khác (huy ⊂ chuyen) không bị coi là gần giống", "")
    at_rules(("X", "gửi mail", "cấm", "#1"), ("X", "gửi emails", "được", "#2"), ("*", "huỷ", "cấm", "#3"), ("X", "chuhuỷ", "được", "#4"),
             ("*", "in", "cấm", "#5"), ("X", "inbox", "được", "#6"))
    check(at_rc("X", "gửi emails") == 10, "an-toan: từ ≥ 4 ký tự ở giữa từ khác (mail ⊂ emails) → gần quy tắc cấm → hỏi", "")
    at_rules(("*", "huỷ", "cấm", "#1"), ("X", "huỷbỏ", "được", "#2"), ("SCR8", "xem", "cấm", "#3"), ("CR8", "xem", "được", "#4"),
             ("X", "xoá dữ liệu có sẵn", "cấm", "#5"), ("X", "xoá có sẵn", "được", "#6"),
             ("X", "ab cd", "cấm", "#7"), ("X", "abcdz", "được", "#8"), ("X", "efghz", "cấm", "#9"), ("X", "ef gh", "được", "#10"))
    for o, a, why in (("X", "huỷbỏ", "từ 3 ký tự ở đầu từ khác (huy ⊂ huybo)"), ("CR8", "xem", "tên hỏi nằm trong tên quy tắc (cr8 ⊂ scr8)"),
                      ("X", "xoá có sẵn", "mọi từ của câu hỏi có trong quy tắc (thiếu bớt từ)"),
                      ("X", "abcdz", "quy tắc viết tách nằm trong câu hỏi viết liền (ab cd ⊂ abcdz)"),
                      ("X", "ef gh", "câu hỏi viết tách nằm trong quy tắc viết liền (ef gh ⊂ efghz)")):
        check(at_rc(o, a) == 10, f"an-toan: gần giống — {why} → hỏi", "")
    at_rules(("X", "gửi mail", "cấm", "#1"), ("X", "gửi emails", "được", "#2"), ("*", "huỷ", "cấm", "#3"), ("X", "chuhuỷ", "được", "#4"),
             ("*", "in", "cấm", "#5"), ("X", "inbox", "được", "#6"))
    check(at_rc("X", "chuhuỷ") == 0 and at_rc("X", "inbox") == 0,
          "an-toan: biên — từ 3 ký tự ở cuối từ khác, từ 2 ký tự ở đầu từ khác không bị coi là gần giống", "")
    for bad_star in (("*, X", "xoá", "cấm", "#1"), ("X", "*, xoá", "cấm", "#1"), ("X", "* xoá", "cấm", "#1"), (["X", "*Y"], "xoá", "cấm", "#1"),
                     ("＊, X", "*", "cấm", "#1"), ("X", "xoá ＊", "cấm", "#1"), ("∗, X", "xoá", "cấm", "#1")):
        at_rules(bad_star, ("Y", "xoá", "được", "#2"))
        r = q("status")
        check(at_rc("Y", "xoá") == 10 and "sai dạng" in r.stdout and "`*` chỉ đứng một mình" in r.stdout,
              f"an-toan: `*` viết lẫn trong tên / cụm ({bad_star[0]} · {bad_star[1]}) → sai dạng (hỏi + status báo)", r.stdout)

    # 2. mức chặt nhất; quy tắc được cụ thể hơn thay quy tắc cấm / hỏi chỉ khi trùng đúng thao tác hỏi
    at_rules(("*", "nhận dữ liệu", "cấm", "#12"), ("MAN-04", "nhận dữ liệu", "được", "#48"), ("X", "in", "được", "#63"),
             ("X", "in", "hỏi", "#64"), ("SCR8", "sửa", "được", "#5"), ("SCR8", "xoá bản ghi", "được", "#6"), ("SCR8", "xoá", "cấm", "#7"))
    check(at_rc("MAN-01", "nhận dữ liệu") == 11, "an-toan: quy tắc * cấm áp cho tên không có quy tắc riêng", "")
    r = q("an-toan", "MAN-04", "nhận dữ liệu")
    check(r.returncode == 0 and "#48" in r.stdout, "an-toan: tên riêng cùng cụm từ thay quy tắc * cấm", r.stdout)
    check(at_rc("MAN-04", "bấm nhận dữ liệu thật") == 11, "an-toan: thao tác khác cụm của quy tắc riêng → quy tắc * cấm vẫn áp", "")
    check(at_rc("X", "in") == 10, "an-toan: cùng tên, cùng cụm được + hỏi → mức chặt nhất (hỏi)", "")
    check(at_rc("SCR8", "xoá") == 11 and at_rc("SCR8", "xoá dữ liệu") == 11 and at_rc("SCR8", "sửa") == 0
          and at_rc("SCR8", "xoá bản ghi") == 0,
          "an-toan: cùng tên — `xoá` cấm; cụm được dài hơn trùng đúng (`xoá bản ghi`) thay; việc khác được", "")
    at_rules(("*", "*", "cấm", "#1"), ("SCR8", "xem", "được", "#2"))
    check(at_rc("SCR8", "xem") == 11, "an-toan: quy tắc `thao_tac: *` cấm (đối tượng *) không bị quy tắc riêng thay", "")
    at_rules(("SCR8", "*", "cấm", "#1"), ("SCR8", "xem", "được", "#2"))
    check(at_rc("SCR8", "xem") == 11, "an-toan: quy tắc `thao_tac: *` cấm không bị quy tắc được cụ thể thay", "")
    at_rules(("*", "xoá", "cấm", "#1"), ("X", "xoá bản nháp", "được", "#2"))
    check(at_rc("X", "xoá bản nháp") == 0 and at_rc("Y", "xoá bản nháp") == 11,
          "an-toan: quy tắc được tên riêng, cụm dài hơn thay quy tắc * cấm — chỉ cho đúng tên đó", "")
    at_rules((["*", "B"], "xoá", "cấm", "#1"), ("A", "xoá", "được", "#2"))
    check(at_rc("A", "xoá") == 0, "an-toan: quy tắc cấm `[*, B]` với tên A là phần `*` → quy tắc được của A (cùng cụm) thay", "")
    at_rules((["*", "A"], "xoá", "cấm", "#1"), ("A", "xoá", "được", "#2"))
    check(at_rc("A", "xoá") == 11, "an-toan: quy tắc cấm `[*, A]` có tên A → cùng tên, cùng cụm → cấm thắng", "")
    at_rules(("*", "gửi thông báo tới người thật", "cấm", "#1"), ("MAN-04", "gửi thông báo tới người thật nhóm test", "được", "#3"),
             ("*", "xoá dữ liệu có sẵn", "hỏi", "#4"), ("MAN-04", "xoá dữ liệu có sẵn QA", "được", "#5"),
             ("Kho", "xoá dữ liệu", "cấm", "#6"), ("Kho", "xoá dữ liệu QA", "được", "#7"))
    check(at_rc("MAN-04", "gửi thông báo tới người thật nhóm test") == 0, "an-toan: quy tắc được cụ thể hơn, trùng đúng → được", "")
    check(at_rc("MAN-04", "gửi thông báo tới người thật nhóm test và gửi thông báo tới người thật") == 11,
          "an-toan: thao tác gộp thêm phần bị cấm → cấm (không mượn quy tắc cụ thể)", "")
    check(at_rc("MAN-04", "xoá dữ liệu có sẵn QA rồi xoá dữ liệu có sẵn") == 10, "an-toan: thao tác gộp thêm phần phải hỏi → hỏi", "")
    check(at_rc("MAN-04", "gửi thông báo tới người thật") == 11, "an-toan: quy tắc riêng không trùng đúng → quy tắc * cấm áp", "")
    check(at_rc("Kho", "xoá dữ liệu QA") == 0 and at_rc("Kho", "xoá dữ liệu") == 11,
          "an-toan: cùng tên, cụm được dài hơn thay cụm cấm ngắn hơn chỉ khi trùng đúng", "")
    for bad_ok in (("SCR8", "*", "được", "#2"), ("*", "in", "được", "#2"), (["X", "*"], "in", "được", "#2")):
        at_rules(("X", "in", "được", "#1"), bad_ok)
        r = q("status")
        check(at_rc("X", "in") == 10 and "sai dạng" in r.stdout and "quy tắc được phải ghi rõ tên đối tượng và cụm thao tác" in r.stdout,
              f"an-toan: quy tắc được có `*` ({bad_ok[0]} · {bad_ok[1]}) → sai dạng (mọi thao tác hỏi + status báo)", r.stdout)

    # 3. gõ không dấu / viết liền / chèn từ / ký tự vô hình / quy tắc ghi gộp không né được quy tắc cấm — kể cả khi chính
    #    cụm gõ lệch đó có quy tắc được trùng đúng
    lech = ("tieu tien that", "xoa du lieu", "loadtest", "xoá toàn bộ dữ liệu", "Xoá Dữ Liệu", "xo​á dữ liệu",
            "sửa bản ghi", "xoá", "İptal", "iptal", "xoá dữ liệu thật của khách", "sửa dữ liệu", "chạy load tests",
            "test load", "load testing", "loadtests")
    at_rules(("*", "tiêu tiền thật", "cấm", "#1"), ("*", "load test", "cấm", "#2"), ("Kho", "xoá dữ liệu", "cấm", "#4"),
             ("Kho", "xoá hoặc sửa bản ghi", "cấm", "#5"), ("Kho", "İptal", "cấm", "#6"), ("*", "xoá, sửa dữ liệu thật", "cấm", "#7"),
             ("Kho", "xem", "được", "#8"), ("Kho", "xem dữ liệu", "được", "#9"), *[("Kho", a, "được", "#10") for a in lech])
    for a in lech:
        r = q("an-toan", "Kho", a)
        check(r.returncode in (10, 11), f"an-toan: `{a}` gần quy tắc cấm → không được", r.stdout)
    check(at_rc("Kho", "tiêu tiền thật") == 11 and at_rc("Kho", "xem") == 0 and at_rc("Kho", "xem dữ liệu") == 0,
          "an-toan: khớp đúng vẫn cấm; thao tác không liên quan vẫn được", "")

    # 4. tên đối tượng: trùng đúng mới áp; gần giống tên có quy tắc cấm (kể cả một phần của tên ghi gộp) → hỏi, kể cả khi
    #    chính tên gõ lệch đó có quy tắc được trùng đúng
    gan = ("màn SCR8", "SCR8/SCR9", "SCR8 và SCR9", "SCR8 SCR9", "Kho", "màn Lương", "LươngList", "Mã hạng", "SCR001",
           "Don hang", "Đơn", "Kho, Lương, Hàng", "Khoản vay", "Thue")
    at_rules(*[(o, "xem", "được", "#1") for o in gan + ("SCR2", "Báo cáo")], ("SCR8", "xem", "cấm", "#2"), ("Kho, Lương", "xem", "cấm", "#3"), ("Kho", "in thử", "được", "#4"),
             ("Mã hàng", "xem", "cấm", "#5"), ("SCR-001", "xem", "cấm", "#6"), ("Đơn hàng", "xem", "cấm", "#7"),
             ("Lương", "in thử", "được", "#8"), ("Thuế", "*", "cấm", "#9"), ("Production DB", "*", "cấm", "#10"))
    for o in ("SCR8.", "`SCR8`", "scr8", "SCR８", "SCR​8", "ĐƠN HÀNG", "scr 001"):
        check(at_rc(o, "xem") == 11, f"an-toan: `{o}` trùng tên có quy tắc cấm → cấm", "")
    for o in gan:
        check(at_rc(o, "xem") == 10, f"an-toan: `{o}` gần tên có quy tắc cấm → hỏi", "")
    check(at_rc("Lương", "in thử") == 0 and at_rc("Kho", "in thử") == 0, "an-toan: quy tắc gộp chỉ chặn thao tác của nó", "")
    check(at_rc("Luồng", "in thử") == 10, "an-toan: `Luồng` khác `Lương` → không mượn quy tắc được của `Lương`", "")
    for o in ("SCR2", "Báo cáo"):
        check(at_rc(o, "xem") == 0, f"an-toan: `{o}` không liên quan tên có quy tắc cấm → theo quy tắc được của nó", "")
    for o in ("SCR08", "SCR 08", "Prodution DB", "Production"):
        check(at_rc(o, "xem") == 10, f"an-toan: `{o}` (gõ lệch, không có quy tắc được trùng đúng) → hỏi", "")

    # 5. file sai dạng / hỏng → mọi thao tác hỏi + status báo
    for bad in ({"doi_tuong": "", "thao_tac": "in", "muc": "cấm"}, {"doi_tuong": [], "thao_tac": "in", "muc": "cấm"},
                {"doi_tuong": ["X", ""], "thao_tac": "in", "muc": "cấm"}, {"doi_tuong": "X", "thao_tac": "", "muc": "cấm"},
                {"doi_tuong": "X", "thao_tac": "!!", "muc": "cấm"}, {"doi_tuong": "X", "thao_tac": ["in"], "muc": "cấm"},
                {"doi_tuong": "X", "thao_tac": "in", "muc": "chặn"}, {"doi_tuong": "X", "thao_tac": "in"}, "X cấm in",
                {"doi_tuong": "*", "thao_tac": "in", "muc": "cấm", "moi_truong": "staging"}):
        at_rules(("X", "in", "được", "#1"), bad)
        r = q("status")
        check(at_rc("X", "in") == 10 and "an-toan.json" in r.stdout and "sai dạng" in r.stdout,
              f"an-toan: quy tắc sai dạng {json.dumps(bad, ensure_ascii=False)[:40]} → mọi thao tác hỏi + status báo", r.stdout)
    at.write_text('{"quy_tac": [{"doi_tuong": "*", "thao_tac": "xoá", "muc": "cấm"}], '
                  '"quy_tac": [{"doi_tuong": "X", "thao_tac": "xoá", "muc": "được"}]}', encoding="utf-8")
    check(at_rc("X", "xoá") == 10 and "khoá lặp" in q("status").stdout, "an-toan: JSON khoá lặp → hỏi + status báo", "")
    at.write_text(json.dumps({"quy_tac": {"doi_tuong": "*"}}), encoding="utf-8")
    check("`quy_tac` phải là danh sách" in q("status").stdout and at_rc("X", "in") == 10,
          "an-toan: `quy_tac` không phải danh sách → hỏi + status báo", "")
    for raw, why in (("", "file rỗng"), ("[]", "phải là object"), ("{}", "thiếu `quy_tac`"),
                     ('{"quy_tắc": [{"doi_tuong": "*", "thao_tac": "xoá", "muc": "cấm"}]}', "khoá lạ ở cấp trên")):
        at.write_text(raw, encoding="utf-8")
        r = q("status")
        check(at_rc("X", "xoá") == 10 and why in r.stdout, f"an-toan: file {why} → hỏi + status báo", r.stdout)
    at.write_bytes('{"quy_tac": [{"doi_tuong": "X", "thao_tac": "xem", "muc": "được"}, {"doi_tuong": "@@", "thao_tac": "*", '
                   '"muc": "cấm"}]}'.encode("utf-8").replace(b"@@", "Màn X".encode("cp1252")))   # tên chép từ nguồn mã hoá khác
    check(at_rc("X", "xem") == 10 and "UTF-8" in q("status").stdout, "an-toan: file không phải UTF-8 → hỏi + status báo", "")
    at_rules({"doi_tuong": "X", "thao_tac": "in", "muc": "được", "$ghi": "ghi chú riêng"})
    check(at_rc("X", "in") == 0 and "an-toan.json" not in q("status").stdout, "an-toan: khoá ghi chú `$…` trong quy tắc được nhận", "")
    at.unlink()
    check(at_rc("X", "in") == 10 and "an-toan.json" not in q("status").stdout,
          "an-toan: chưa có file → không quy tắc nào (hỏi), status không báo lỗi", "")
    at.write_text("\ufeff" + json.dumps({"quy_tac": [{"doi_tuong": "X", "thao_tac": "in", "muc": "được"}]}), encoding="utf-8")
    check(at_rc("X", "in") == 0 and "an-toan.json" not in q("status").stdout, "an-toan: file có BOM (Notepad / PowerShell) vẫn đọc được", "")
    at.write_text("{hỏng", encoding="utf-8")
    check(at_rc("MAN-01", "in") == 10 and "an-toan.json không đọc được" in q("status").stdout, "an-toan: file hỏng → hỏi + status nhắc", "")
    at.write_text(at_keep, encoding="utf-8")
    r = q("lessons", "--archive")
    check("Đã cất 1" in r.stdout and "kho chung" not in les.read_text() and "kho chung" in (vp / "qa/LESSONS-archive.md").read_text(),
          "lessons --archive: cất dòng đã nâng sang LESSONS-archive.md", r.stdout)
    dec = vp / "qa/DECISIONS.md"
    dec0 = dec.read_text()
    dec.write_text(dec0.rstrip("\n") + "\n| 1 | 2026-09-01 | run 1 | Được gửi mail thật? | \"không gửi mail\" | người dùng |\n"
                   "| 2 | 2026-09-02 | Upload | Giới hạn file? | \"10MB\" | người dùng |\n"
                   "| 3 | 2026-09-03 | run 2 | Đổi ý (thay #1) | \"gửi tới hộp test được\" | người dùng |\n"
                   "| 4 | 2026-09-04 | run 3 | Đổi ý lần nữa (thay #3) | \"chỉ hộp Mailpit\" | người dùng |\n"
                   "| 10 | 2026-09-05 | Upload | Định dạng? | \"chỉ PNG\" | người dùng |\n")
    r = q("decisions", "--for", "không GỬI")
    check("#1 " in r.stdout and "#3 (trỏ về" in r.stdout and "#4 (trỏ về" in r.stdout and "10MB" not in r.stdout,
          "decisions --for: lọc theo từ khoá (không phân biệt hoa thường), kèm chuỗi dòng sau trỏ về (#1 ← #3 ← #4)", r.stdout)
    r = q("decisions", "2")
    check("10MB" in r.stdout and "không gửi" not in r.stdout, "decisions <số>: lấy đúng dòng (số trần — `#` là chú thích trong shell)",
          r.stdout)
    r = q("decisions", "--for", "10")
    check("10MB" in r.stdout and "chỉ PNG" not in r.stdout, "decisions --for 10: số sau --for là từ khoá, không phải số dòng",
          r.stdout)
    dec.write_text(dec.read_text() + "| 2 | 2026-09-06 | run 4 | Số trùng | \"ok\" | người dùng |\n")
    r = q("decisions", "2")
    check("số dòng trùng: #2" in r.stdout and "10MB" in r.stdout and "Số trùng" in r.stdout and "khớp #2: 2" in r.stdout,
          "decisions: số dòng trùng → cảnh báo, hiện đủ cả hai dòng, đếm đúng", r.stdout)
    dec.write_text(dec0)
    hs2 = run([sys.executable, str(tmp / "inst5/.claude/qa-scripts/hook_session.py")], tmp, {"CLAUDE_PROJECT_DIR": str(tmp / "khong-co")}, "{}")
    check(hs2.returncode == 0, "hook_session: không có qa/ → không làm hỏng phiên", hs2.stderr)

    print("\n[16a] quy trình bắt buộc: nạp toàn văn, bài học chỉ tiêu đề")
    qa_md, les0 = vp / "qa/QA.md", les.read_text()
    qa0 = qa_md.read_text()
    les.write_text(les0.rstrip("\n") + "\n| 2026-09-05 | cách làm | **Gõ ô số chờ focus** — bấm vào ô, chờ 300 ms rồi mới gõ; "
                   "chi tiết riêng chỉ có ở bài học | lời người dùng | mới | web |\n")
    hs = run([sys.executable, str(vp / ".claude/qa-scripts/hook_session.py")], vp, {"CLAUDE_PROJECT_DIR": str(vp)}, "{}")
    check("chi tiết riêng chỉ có ở bài học" in hs.stdout and "Quy trình bắt buộc của dự án" not in hs.stdout,
          "chưa có §Quy trình bắt buộc → bài học vẫn nạp toàn văn như cũ", hs.stdout)
    check(qa0.count("## Quy trình bắt buộc") == 1, "mẫu QA.md có sẵn §Quy trình bắt buộc (trống)", "")
    qa_md.write_text(qa0.replace("\n## Nguồn tài liệu", "<!-- chú thích không nạp -->\n"
                                 "1. Mỗi màn: chạy normal + abnormal mọi ô (LESSONS 2026-09-05)\n\n2. Xong màn: review rồi mới báo\n\n## Nguồn tài liệu", 1))
    hs = run([sys.executable, str(vp / ".claude/qa-scripts/hook_session.py")], vp, {"CLAUDE_PROJECT_DIR": str(vp)}, "{}")
    check(hs.returncode == 0 and "1. Mỗi màn: chạy normal + abnormal" in hs.stdout and "2. Xong màn: review" in hs.stdout
          and "chú thích không nạp" not in hs.stdout and "trích NGUYÊN VĂN" in hs.stdout,
          "có §Quy trình bắt buộc → hook nạp toàn văn quy trình, bỏ chú thích", hs.stdout)
    check("Gõ ô số chờ focus" in hs.stdout and "chi tiết riêng chỉ có ở bài học" not in hs.stdout and "lessons --for" in hs.stdout,
          "có §Quy trình bắt buộc → bài học chỉ hiện tiêu đề in đậm, kèm nhắc `lessons --for`", hs.stdout)
    r = q("lessons", "--for", "web")
    check("chi tiết riêng chỉ có ở bài học" in r.stdout, "lessons --for vẫn trả toàn văn bài học", r.stdout)
    # Claude Code cắt đầu ra hook > 10.000 ký tự (chỉ còn ~2KB đầu) → quy trình dài + nhiều bài học vẫn phải vừa trần
    les_big = les.read_text() + "".join(f"| 2026-08-{i % 28 + 1:02d} | cách làm | **Bài dài số {i}** — {'chi tiết ' * 40} | x | mới | "
                                        f"phạm vi-{i % 7} |\n" for i in range(60))
    les.write_text(les_big)
    ana = vp / "qa/ANALYSIS.md"
    ana0 = ana.read_text()
    ana.write_text("# ANALYSIS\n\n## 5. Điểm mơ hồ\n| # | Điểm chưa rõ | Đề xuất | Rủi ro nếu sai | Trả lời |\n|---|---|---|---|---|\n"
                   + "".join(f"| {i} | Câu hỏi dài số {i} {'chưa rõ ' * 80} | x | y | |\n" for i in range(1, 8)) + "\n## 6. Rủi ro\n")
    hook_out = lambda: run([sys.executable, str(vp / ".claude/qa-scripts/hook_session.py")], vp, {"CLAUDE_PROJECT_DIR": str(vp)}, "{}")
    qa_md.write_text(qa0.replace("\n## Nguồn tài liệu", "".join(f"{i}. Bước bắt buộc số {i} — {'nội dung ' * 12}\n"
                                                              for i in range(1, 50)) + "BƯỚC-CUỐI-PHẢI-CÓ\n\n## Nguồn tài liệu", 1))
    hs = hook_out()
    check(hs.returncode == 0 and len(hs.stdout) < 10000 and "BƯỚC-CUỐI-PHẢI-CÓ" in hs.stdout and "Phạm vi các bài" in hs.stdout
          and "phạm vi-3" in hs.stdout and "lessons --for" in hs.stdout and "Câu hỏi dài số 5" in hs.stdout,
          "quy trình dài + 61 bài học + 7 câu hỏi chờ dài → hook vừa trần 10.000 ký tự, quy trình đủ, có danh mục phạm vi bài học",
          f"{len(hs.stdout)} ký tự")
    qa_md.write_text(qa0.replace("\n## Nguồn tài liệu", "".join(f"{i}. {'rất dài ' * 30}\n" for i in range(1, 80))
                                 + "\n## Nguồn tài liệu", 1))
    hs = hook_out()
    check(len(hs.stdout) < 10000 and "ĐỌC NGAY" in hs.stdout and "trích NGUYÊN VĂN" in hs.stdout and "Câu hỏi dài số 1" in hs.stdout
          and "Phạm vi các bài" not in hs.stdout and re.search(r"còn \d+ bài học không hiện", hs.stdout),
          "quy trình quá trần → tự cắt ở cuối dòng + bảo đọc QA.md; luật, câu hỏi chờ, dòng đếm bài học vẫn còn",
          f"{len(hs.stdout)} ký tự\n{hs.stdout[-400:]}")
    ana.write_text(ana0)
    qa_md.write_text(qa0)                                   # chưa có quy trình → bài học toàn văn, không vừa thì hạ tiêu đề
    les.write_text(les0.rstrip("\n") + "\n" + "".join(f"| 2026-08-{i % 28 + 1:02d} | cách làm | **Bài số {i}** — {'chi tiết ' * 40} "
                                                       f"| x | mới | |\n" for i in range(40)))
    hs = hook_out()
    check(len(hs.stdout) < 10000 and all(f"Bài số {i}**" in hs.stdout or f"Bài số {i} (" in hs.stdout for i in range(40))
          and "chi tiết chi tiết" in hs.stdout and "Phạm vi các bài" not in hs.stdout,
          "chưa có quy trình, bài học toàn văn quá trần → bài mới nhất toàn văn, mọi bài còn lại vẫn có tiêu đề",
          f"{len(hs.stdout)} ký tự")
    r = run([sys.executable, "-c", "import sys; sys.path.insert(0, '.claude/qa-scripts'); import qa_check as q; "
             "print(q.lessons_brief(limit=3, full=False))"], vp, {"CLAUDE_PROJECT_DIR": str(vp)})
    check(r.stdout.count("\n- [") == 2 and "bài học không hiện ở đây" in r.stdout,
          "lessons --brief quá giới hạn số bài → vẫn báo còn bài không hiện", r.stdout)
    les.write_text(les0.rstrip("\n") + "\n| 2026-09-05 | cách làm | **Gõ ô số chờ focus** — bấm vào ô, chờ 300 ms rồi mới gõ; "
                   "chi tiết riêng chỉ có ở bài học | lời người dùng | mới | web |\n")
    qa_md.write_text(qa0.replace("\n## Nguồn tài liệu", "1. Mỗi màn: chạy normal + abnormal mọi ô (LESSONS 2026-09-05)\n\n"
                                 "2. Xong màn: review rồi mới báo\n\n## Nguồn tài liệu", 1))
    hs = run([sys.executable, str(vp / ".claude/qa-scripts/hook_session.py")], vp, {"CLAUDE_PROJECT_DIR": str(vp)}, "{}")
    check("Phạm vi các bài" not in hs.stdout and "Gõ ô số chờ focus" in hs.stdout and "2. Xong màn: review" in hs.stdout,
          "đủ chỗ → hook in như cũ (không danh mục phạm vi, không cắt)", hs.stdout[-500:])
    les.write_text(les.read_text().rstrip("\n") + "\n| 2026-09-07 | cách làm | **Bảo mật thông tin dự án** — không publish | lời người dùng | mới | mọi việc |\n")
    r = q("lessons", "--for", "web")
    check("Bảo mật thông tin dự án" in r.stdout, "lessons --for: bài phạm vi `mọi việc` luôn được lấy như bài phạm vi trống", r.stdout)
    r = run([sys.executable, "-c", "import sys; sys.path.insert(0, '.claude/qa-scripts'); import qa_check as q; print(q.field("
             "'## Quy trình bắt buộc\\n- Môi trường: giả\\n### A\\n## Môi trường\\n- Môi trường: thật\\n', 'Môi trường'))"],
            vp, {"CLAUDE_PROJECT_DIR": str(vp)})
    check(r.stdout.strip() == "thật", "field(): dòng `- Khoá:` trong §Quy trình bắt buộc không thay giá trị khoá thật", r.stdout + r.stderr)
    r = q("lessons", "--for", "web", "--kind", "sự cố")
    check("Staging hết phiên" in r.stdout and "chi tiết riêng" not in r.stdout and "sự cố" not in r.stdout.splitlines()[0].split("·")[0],
          "lessons --for … --kind: chỉ lấy đúng loại, giá trị --kind không bị coi là từ khoá", r.stdout)
    r = q("lessons", "--brief", "--full")
    check("chi tiết riêng chỉ có ở bài học" in r.stdout, "lessons --brief --full: toàn văn dù đã có quy trình", r.stdout)
    r = run([sys.executable, "-c", "import sys; sys.path.insert(0, '.claude/qa-scripts'); import qa_check as q; "
             "print(q.lesson_title('Chạy checklist PT (mỗi màn) — làm đúng theo các điểm đã chốt: (1) đếm')); "
             "print(q.lesson_title('x' * 300)[-1])"], vp, {"CLAUDE_PROJECT_DIR": str(vp)})
    check(r.stdout.splitlines() == ["Chạy checklist PT (mỗi màn)", "…"], "lesson_title: không in đậm → cắt câu đầu; quá dài → cắt + …", r.stdout)
    les.write_text(les0.rstrip("\n") + "\n| 2026-09-06 | cách làm | " + "bài dài không tiêu đề " * 40 + "| x | mới | |\n")
    qa_md.write_text(qa_md.read_text().replace("- Việc tiếp theo: ", "- Việc tiếp theo: " + "lịch sử chạy " * 150, 1))
    r = q("lessons")
    check("chưa mở đầu bằng **tiêu đề**" in r.stdout and "`Việc tiếp theo` dài" in r.stdout,
          "lessons: nhắc bài dài thiếu tiêu đề + dòng QA.md thành nhật ký", r.stdout)
    check("`Việc tiếp theo` dài" in q("status").stdout, "status: cùng nhắc dòng QA.md quá dài", "")
    qa_md.write_text(qa0.replace("\n## Nguồn tài liệu", "\n3. Mỗi màn: chụp ca normal. Cập nhật 2026-09-01: thêm ca trống.\n"
                                 "   Cập nhật 2026-09-02: bỏ ca trống.\n4. Xong: báo. Cập nhật 2026-09-03: báo kèm ảnh.\n\n## Nguồn tài liệu", 1))
    r = q("status")
    check("bước 3 có ≥ 2 câu「Cập nhật」" in r.stdout and "bước 4" not in r.stdout,
          "status: bước quy trình có ≥ 2 câu「Cập nhật」(kể cả dòng nối) → nhắc viết lại 1 câu; 1 câu → im", r.stdout)
    qa_md.write_text(qa0.replace("\n## Nguồn tài liệu", "\n3. Mỗi màn: chụp. Cập nhật 01/09/2026: thêm ca trống. Cập nhật 2026-9-2: bỏ.\n"
                                 "\n## Nguồn tài liệu", 1))
    check("bước 3 có ≥ 2 câu「Cập nhật」" in q("status").stdout, "status: câu「Cập nhật」ghi ngày dd/mm/yyyy hay thiếu số 0 vẫn được đếm", "")
    qa_md.write_text(qa0)
    les.write_text(les0)
    stx = json.loads((vp / ".claude/settings.json").read_text())
    stx["hooks"]["UserPromptSubmit"] = []
    (vp / ".claude/settings.json").write_text(json.dumps(stx))
    r = run([sys.executable, str(REPO / "install.py"), str(vp), "--update"], tmp)
    stx = json.loads((vp / ".claude/settings.json").read_text())
    check("hook_prompt" not in json.dumps(stx["hooks"]) and "đã gỡ hook hook_prompt" in r.stdout,
          "--update không thêm lại hook_prompt người dùng đã gỡ", r.stdout + json.dumps(stx["hooks"]))

    print("\n[16] review lần 9: trích dẫn, lessons --archive, nhập/xuất CSV, hook của người dùng")
    (vp / "docs/api.md").write_text("Trường `user_id` bắt buộc. Hệ số 2\\*3 = 6.\nXem [chính sách bảo mật](http://x) để biết thêm.\nA là đầu. B là giữa. C là cuối.\n")
    (vp / "docs/Đặc tả v2.md").write_text("Tên hiển thị tối đa 50 ký tự.\n")
    vq = lambda src, qt: run([sys.executable, "-c", "import sys; sys.path.insert(0, '.claude/qa-scripts'); import qa_check as q; "
                              f"print(q.verify_quote({src!r}, {qt!r})[0])"], vp, {"CLAUDE_PROJECT_DIR": str(vp)}).stdout.strip()
    check(vq("docs/api.md §1", "Trường user_id bắt buộc") == "khớp" and vq("docs/api.md", "Hệ số 2*3 = 6") == "khớp",
          "trích có `_`/`*` (tên trường snake_case) khớp tài liệu", vq("docs/api.md", "Trường user_id bắt buộc"))
    check(vq("docs/api.md", "Xem chính sách bảo mật để biết thêm") == "khớp", "link markdown trong tài liệu không làm lệch trích dẫn")
    check(vq("docs/api.md", "C là cuối … A là đầu") == "lệch" and vq("docs/api.md", "A là đầu … C là cuối") == "khớp",
          "đoạn quanh `…` phải đúng thứ tự")
    check(vq("docs/api.md", "A") == "thiếu-trích", "trích quá ngắn (1 chữ) không được tính là khớp")
    check(vq("`docs/Đặc tả v2.md` §1", "Tên hiển thị tối đa 50 ký tự") == "khớp" and vq("docs/Đặc tả v2.md §1", "Tên hiển thị tối đa 60 ký tự") == "lệch",
          "đường dẫn nguồn có dấu cách vẫn được mở và đối chiếu")
    vpt = vpf.read_text()
    vpf.write_text(vpt.replace("| VP-DK-002 | REQ-DK-1 | Mật khẩu | Mật khẩu 7 ký tự bị từ chối | abnormal | giá trị biên | R1 | docs/prd.md §2 | Mật khẩu phải có … 8 ký tự | nháp |",
                               "| VP-DK-002 | REQ-DK-1 | Mật khẩu | Mật khẩu 7 ký tự bị từ chối | abnormal | giá trị biên | R1 | docs/prd.md §2 | Mật khẩu phải có … 8 ký tự | duyệt lại |"))
    check("VP-DK-002 chưa `duyệt`" in q("tc").stdout, "trạng thái `duyệt lại` không bị coi là đã duyệt", q("tc").stdout)
    vpf.write_text(vpt)
    tcx = (tcd / "dang-ky.md").read_text()
    (tcd / "dang-ky.md").write_text(tcx.replace("- Nguồn: BUG-001", "- VP: VP-LOGINX\n- Nguồn: BUG-001"))
    check("TC-DK-004: trường VP `VP-LOGINX` không đọc được" in q("tc").stdout, "VP gõ sai vẫn bị báo cả ở TC tái hiện bug", q("tc").stdout)
    (tcd / "dang-ky.md").write_text(tcx)
    les.write_text(les.read_text().rstrip("\n") + "\n| 2026-09-05 | cách làm | Luôn chụp URL bar | x | bỏ | |\n"
                   "| 2026-09-20 | cách làm | Luôn chụp URL bar | y | mới | web |\n| 2026-09-06 | lỗi | Ô có \\| gạch | z | bỏ | |\n")
    r = q("lessons", "--archive")
    lt, at = les.read_text(), (vp / "qa/LESSONS-archive.md").read_text()
    check("Đã cất 2" in r.stdout and "| 2026-09-20 | cách làm | Luôn chụp URL bar | y | mới | web |" in lt and at.count("Luôn chụp URL bar") == 1
          and "Ô có \\| gạch" in at and "Ô có" not in lt, "lessons --archive: cất đúng dòng (không cuốn theo dòng `mới` trùng chữ, xử lý `\\|`)", r.stdout + lt + at)
    check("Staging hết phiên" in q("lessons", "--for", "Web").stdout, "lessons --for không phân biệt hoa thường")
    (vp / "qa/testcases/pha.md").write_text("## TC-PHA-001 — Công thức trong dữ liệu\n- REQ: REQ-DK-1\n- VP: VP-DK-001\n- Target: web\n- Loại: phá-đầu-vào\n"
                                             "- Kiểu: abnormal (payload)\n- Mức: R1\n- Nguồn: REQ-DK-1\n- Dữ liệu: =HYPERLINK(\"http://evil\",\"x\")\n"
                                             "- Ô ma trận: khách × sửa = ✗\n- Bước:\n  1. Nhập\n- Kỳ vọng:\n  1. Hiện như chữ thường\n- Bằng chứng cần: ảnh\n")
    q("export", "tc", "--out", "qa/export/tc2.csv")
    ex = (vp / "qa/export/tc2.csv").read_text(encoding="utf-8-sig")
    check("'=HYPERLINK" in ex and "abnormal (payload)" in ex and "khách × sửa = ✗" in ex,
          "export: chống chèn công thức Excel, giữ chú thích và Ô ma trận", ex[-400:])
    (vp / "qa/testcases/pha.md").unlink()
    c2 = vp / "qa/export/nhap2.csv"
    c2.write_text("Mã VP,REQ,Quan điểm,Kiểu,Nguồn,Trích nguyên văn,Trạng thái\nVP-NK-001,REQ-DK-1,Mật khẩu rỗng bị từ chối,abnormal,docs/prd.md,x y z,nháp\n", encoding="utf-8")
    r = q("import", "vp", str(c2), "--feature", "nhap-khau")
    check("Đã nhập 1" in r.stdout and "Mật khẩu rỗng bị từ chối" in (vp / "qa/viewpoints/nhap-khau.md").read_text(),
          "import vp: cột `Quan điểm` không đè cột `Mã VP`", r.stdout)
    c3 = vp / "qa/export/nhap3.csv"
    c3.write_text('ID,Tiêu đề,REQ\nTC-DUP-001,"dòng1\ndòng2",REQ-DK-1\nTC-DUP-001,lặp,REQ-DK-1\n', encoding="utf-8")
    r = q("import", "tc", str(c3), "--feature", "dup")
    body = (tcd / "dup.md").read_text()
    check("## TC-DUP-001 — dòng1 dòng2" in body and body.count("## TC-DUP-001") == 1 and "trùng trong chính file CSV" in r.stdout,
          "import tc: tiêu đề nhiều dòng gộp một dòng, mã trùng trong CSV bị báo", r.stdout + body)
    r = q("import", "tc", "khong-co.csv", "--feature", "x")
    check(r.returncode == 2 and "Traceback" not in r.stderr, "import file không có → báo lỗi gọn, không traceback", r.stderr)
    stx = json.loads((vp / ".claude/settings.json").read_text())
    stx["hooks"].setdefault("SessionStart", []).append({"hooks": [{"type": "command", "command": "python3 .claude/qa-scripts/qa_check.py status"}]})
    (vp / ".claude/settings.json").write_text(json.dumps(stx))
    run([sys.executable, str(REPO / "install.py"), str(vp), "--update"], tmp)
    run([sys.executable, str(REPO / "install.py"), str(vp), "--update", "--settings-local"], tmp)
    stl = json.loads((vp / ".claude/settings.json").read_text())
    check("qa_check.py status" in json.dumps(stl) and "hook_session" not in json.dumps(stl),
          "--update/chuyển settings không gỡ hook người dùng tự thêm trỏ vào qa-scripts", json.dumps(stl))
    old_an = vp / "qa/ANALYSIS.md"
    old_an.write_text(old_an.read_text().replace("Trích nguyên văn", "Trích"))
    r = run([sys.executable, str(REPO / "install.py"), str(vp), "--update"], tmp)
    check("chưa có cột `Trích nguyên văn`" in r.stdout, "--update báo khuôn workspace cũ cần gộp tay", r.stdout)

    print("\n[16b] bảng có thêm cột vẫn đọc đúng · lệnh DB qua PowerShell phải hỏi")
    saved = {p: p.read_text() for p in (vp / "qa/ANALYSIS.md", vp / "qa/SCOPE.md", les)}
    (vp / "qa/ANALYSIS.md").write_text(
        "# ANALYSIS\n\n## 5. Điểm mơ hồ\n| # | Ưu tiên | Điểm chưa rõ | Đề xuất | Rủi ro nếu sai | Trả lời |\n|---|---|---|---|---|---|\n"
        "| 1 | Cao | Câu đã trả lời | x | y | Người dùng: \"có\" |\n| 2 | Cao | Câu còn chờ | x | y | |\n\n## 6. Rủi ro\n")
    r = q("status")
    check("câu hỏi chờ trả lời: 1" in r.stdout and "#2 Câu còn chờ" in r.stdout and "Câu đã trả lời" not in r.stdout,
          "ANALYSIS §5 thêm cột `Ưu tiên`: vẫn nhận đúng câu chưa trả lời", r.stdout)
    r = run([sys.executable, str(vp / ".claude/qa-scripts/hook_session.py")], vp, {"CLAUDE_PROJECT_DIR": str(vp)})
    check("Câu còn chờ" in r.stdout and "Câu đã trả lời" not in r.stdout, "hook đầu phiên nhắc câu hỏi còn chờ khi bảng có thêm cột", r.stdout)
    def levels(head: str, row: str) -> str:
        (vp / "qa/SCOPE.md").write_text(f"# SCOPE\n\n## 2. Phạm vi\n{head}\n|{'---|' * head.count('|', 1)}\n{row}\n\n## 3. Ngoài phạm vi\n")
        return run([sys.executable, "-c", "import sys; sys.path.insert(0, '.claude/qa-scripts'); import qa_check as q; "
                    "print(q.scope_levels(False))"], vp, {"CLAUDE_PROJECT_DIR": str(vp)}).stdout.strip()
    sl0 = levels("| REQ | Mô tả ngắn | Target | Mức | Loại test |", "| REQ-DK-1 | Đăng ký | web | R1 | chức năng |")
    sl = levels("| REQ | Mô tả ngắn | Target | Ghi chú | Mức | Loại test |", "| REQ-DK-1 | Đăng ký | web | R3 cũ đã bỏ | R1 | chức năng |")
    check(sl0 == sl == "{'REQ-DK-1': 'R1'}", "SCOPE §2 thêm cột trước `Mức`: mức R vẫn đọc theo tên cột", sl0 + " | " + sl)
    les.write_text("# LESSONS\n\n| Ngày | Loại | Ghi chú | Bài học | Nguồn | Trạng thái | Phạm vi áp |\n|---|---|---|---|---|---|---|\n"
                   "| 2026-10-01 | cách làm | x | Hỏi trước khi chạy | lời người dùng | mới | |\n")
    check("Bài học mới chưa áp: 1" in q("status").stdout, "LESSONS thêm cột: status vẫn đếm đúng bài `mới`", q("status").stdout)
    for p, t in saved.items():
        p.write_text(t)
    ask = [x for f in ("settings.json", "settings.local.json") if (vp / ".claude" / f).is_file()
           for x in json.loads((vp / ".claude" / f).read_text()).get("permissions", {}).get("ask", [])]
    check(all(f"PowerShell({c}:*)" in ask for c in ("psql", "mysql", "mongosh", "redis-cli", "sqlcmd", "sqlplus")),
          "lệnh DB qua PowerShell (Windows) cũng phải hỏi trước", json.dumps(ask))

    print("\n[16c] TC do người chạy tay · ngôn ngữ bàn giao khi xuất CSV")
    tay = tcd / "tay.md"
    tay_tc = ("## TC-TAY-001 — In phiếu ra máy in thật\n- REQ: REQ-DK-1\n- Target: web\n- Loại: chức năng\n- Kiểu: normal\n"
              "- Mức: R1\n- Nguồn: BUG-001\n- Thực hiện: {th}\n- Bước:\n  1. Bấm In\n- Kỳ vọng:\n  1. Máy in ra một trang\n"
              "- Bằng chứng cần: ảnh trang in\n")
    tay.write_text(tay_tc.format(th="robot"))
    check("`Thực hiện: robot`" in q("tc").stdout, "TC: giá trị `Thực hiện` lạ bị báo", q("tc").stdout)
    tay.write_text(tay_tc.format(th="người"))
    r = q("new-run", "tay", "TC-TAY-001")
    rid = re.search(r"run-id: (\S+)", r.stdout).group(1)
    rl = vp / "qa/runs" / rid / "RUNLOG.md"
    check("TC do người thực hiện: 1" in r.stdout and "TC do người thực hiện (giao cho người dùng" in rl.read_text(),
          "new-run: liệt kê TC do người thực hiện, ghi vào RUNLOG", r.stdout)
    ev = vp / "qa/evidence" / rid / "TC-TAY-001"
    ev.mkdir(parents=True, exist_ok=True)
    (ev / "01-trang-in.jpg").write_bytes(b"x")
    rl.write_text(rl.read_text().replace("| TC-TAY-001 | CHƯA CHẠY | | | |",
                                         f"| TC-TAY-001 | PASS | 2026-10-01 | qa/evidence/{rid}/TC-TAY-001/ | |"))
    check("thiếu `nguoi-thuc-hien.md`" in q("run", rid).stdout, "run: TC người làm có PASS mà thiếu nguoi-thuc-hien.md → lỗi", q("run", rid).stdout)
    (ev / "nguoi-thuc-hien.md").write_text("- Người làm: tester nhóm B\n- Lúc: 2026-10-01 10:00\n- Kết quả họ báo: \"in ra 1 trang\"\n")
    r = q("run", rid)
    check("nguoi-thuc-hien" not in r.stdout and "người thực hiện 1" in r.stdout, "run: đủ nguoi-thuc-hien.md → hết lỗi, đếm riêng TC người làm", r.stdout)
    r = q("export", "tc", "--out", "qa/export/en.csv", "--lang", "en")
    en = (vp / "qa/export/en.csv").read_text(encoding="utf-8-sig")
    check(r.returncode == 0 and en.startswith("ID,Title,Requirement ID,Viewpoint ID") and "Executed by (agent/human)" in en
          and "nội dung ô vẫn là tiếng Việt" in r.stdout, "export --lang en: tiêu đề cột tiếng Anh + nhắc nội dung chưa dịch", en[:200] + r.stdout)
    r = q("import", "tc", "qa/export/en.csv", "--feature", "nhap-en")
    back = (tcd / "nhap-en.md").read_text() if (tcd / "nhap-en.md").exists() else ""
    check("Đã nhập 0" in r.stdout and "đã có" in r.stdout, "import lại file tiêu đề tiếng Anh: nhận đúng cột ID (mã trùng bị bỏ qua)", r.stdout + back)
    c4 = vp / "qa/export/en2.csv"
    c4.write_text(en.replace("TC-TAY-001", "TC-TAYEN-001").split("\n")[0] + "\n"
                  + next(l for l in en.replace("TC-TAY-001", "TC-TAYEN-001").split("\n") if l.startswith("TC-TAYEN-001")) + "\n", encoding="utf-8")
    q("import", "tc", str(c4), "--feature", "nhap-en")
    back = (tcd / "nhap-en.md").read_text() if (tcd / "nhap-en.md").exists() else ""
    check("## TC-TAYEN-001 — In phiếu ra máy in thật" in back and "- Thực hiện: người" in back and "1. Bấm In" in back,
          "import file tiêu đề tiếng Anh: map đúng về trường của kit", back)
    for f in (tcd / "nhap-en.md", tay):
        f.unlink(missing_ok=True)
    qam = vp / "qa/QA.md"
    qa_txt = qam.read_text()
    qam.write_text(re.sub(r"(?m)^- Ngôn ngữ bàn giao:.*$", "- Ngôn ngữ bàn giao: ja <!-- x -->", qa_txt)
                   if "Ngôn ngữ bàn giao" in qa_txt else qa_txt + "\n- Ngôn ngữ bàn giao: ja\n")
    r = q("export", "vp", "--out", "qa/export/ja.csv")
    check("観点ID" in (vp / "qa/export/ja.csv").read_text(encoding="utf-8-sig"), "export đọc `Ngôn ngữ bàn giao: ja` ở QA.md", r.stdout)
    r = q("export", "tc", "--lang", "klingon")
    check(r.returncode == 2 and "chưa hỗ trợ" in r.stderr, "ngôn ngữ không hỗ trợ → báo lỗi, không xuất", r.stderr)
    qam.write_text(qa_txt)

    print("\n[17] cài vào thư mục chưa có")
    nd = tmp / "moi" / "du-an-dat-lich"
    r = run([sys.executable, str(REPO / "install.py"), str(nd), "--name", "Đặt lịch"], tmp)
    check(r.returncode == 0 and (nd / "qa/QA.md").exists() and (nd / "docs").is_dir() and "Tiếp theo" in r.stdout and "/qa-analyze docs" in r.stdout,
          "thư mục dự án chưa có → tự tạo, kèm docs/ và hướng dẫn từng bước", r.stdout + r.stderr)
    r = run([sys.executable, str(REPO / "install.py"), str(tmp / "chua-co"), "--update"], tmp)
    check(r.returncode == 2 and not (tmp / "chua-co").exists(), "--update vào thư mục chưa có → báo lỗi, không tạo", r.stderr)
    f = tmp / "la-file.txt"; f.write_text("x")
    check(run([sys.executable, str(REPO / "install.py"), str(f)], tmp).returncode == 2, "đường dẫn là file → báo lỗi")
    check(not (proj / "docs").exists(), "cài vào repo đã có sẵn nội dung → không tự thêm docs/")

    print("\n[18] không chép trùng nguyên văn giữa skill / lệnh / agent")
    check(not dup_passages(), "không đoạn nào ≥ 25 từ lặp nguyên văn ở 2 file (luật viết một chỗ, nơi khác trỏ tới)",
          "\n".join(dup_passages()[:5]))
    print(f"\n{'=' * 50}\n  {OK} ✓ · {BAD} ✗")
    if keep:
        print(f"  giữ thư mục nháp: {tmp}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if BAD else 0


if __name__ == "__main__":
    if not sys.flags.utf8_mode:      # Windows: mặc định cp1252 → đọc/ghi tiếng Việt vỡ; chạy lại chính nó ở chế độ UTF-8
        os.environ["PYTHONUTF8"] = "1"                 # tiến trình con (install, qa_check, hook) cũng UTF-8
        sys.exit(subprocess.call([sys.executable, "-X", "utf8", *sys.argv]))
    sys.exit(main())
