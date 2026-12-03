#!/usr/bin/env python3
"""hook_prompt.py — hook UserPromptSubmit: tin nhắn trông như người dùng SỬA CÁCH LÀM → nhắc ghi bài học ngay.

Vì sao: luật "ghi LESSONS khi bị sửa lưng" nằm trong skill, agent dễ quên giữa lượt dài. Hook chỉ NHẮC (thêm ngữ
cảnh), không chặn, không tự ghi — agent vẫn phải tự xét đây có phải sửa lưng không. Không có qa/ → im lặng.

Thêm: ngữ cảnh phiên vượt `QA.md` dòng `Ngưỡng bàn giao (token):` (không khai → HANDOFF_DEFAULT; 0 = tắt) → nhắc bàn giao
rồi /clear ở ranh giới đơn vị việc, trước khi Claude Code tự nén ngữ cảnh (nén làm mất chi tiết, dễ sinh lỗi lặt vặt).
Chỉ đọc đuôi log phiên (`transcript_path`); lỗi gì cũng im lặng.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

PATTERNS = [
    r"lần sau", r"từ (?:giờ|nay|sau)(?: trở đi)?", r"\bđừng\b", r"không được tự", r"sai rồi", r"không phải (?:như )?(?:vậy|thế)",
    r"sao (?:lại|không|cứ)", r"tại sao (?:lại )?tự", r"tự (?:ý|suy diễn|suy ra|nghĩ ra|bịa|đoán|đặt)", r"đã (?:bảo|nói) (?:là|rồi)",
    r"bao nhiêu lần", r"lại quên", r"nhớ (?:là|giùm|giúp|nhé|kỹ)", r"ghi nhớ", r"rút kinh nghiệm", r"phải hỏi",
]   # không dùng "luôn luôn" / "không bao giờ": hay gặp trong yêu cầu bình thường ("không bao giờ được trống") → nhắc nhầm

HANDOFF_KEY = "Ngưỡng bàn giao (token)"
HANDOFF_DEFAULT = 150000    # token — dự án đổi ở QA.md; 0 = tắt
TAIL_BYTES = 256 * 1024     # chỉ đọc chừng này byte cuối log phiên — hook chạy mỗi tin nhắn, phải nhanh


def context_tokens(path: str) -> int:
    """Ngữ cảnh (token) của lượt trả lời gần nhất trong log phiên — đọc đuôi file. Không đọc được → 0."""
    p = Path(path) if path else None
    if not p or not p.is_file():
        return 0
    with p.open("rb") as f:
        size = f.seek(0, 2)
        for window in (TAIL_BYTES, TAIL_BYTES * 8, TAIL_BYTES * 64):   # dòng log có ảnh / kết quả lớn có thể dài hơn 256 KB
            f.seek(max(0, size - window))
            lines = f.read().decode("utf-8", errors="replace").splitlines()
            for line in reversed(lines):
                if '"compact_boundary"' in line:
                    return 0                                 # vừa nén: usage phía trước đã hết hiệu lực
                if '"usage"' not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(o, dict) or o.get("isSidechain"):
                    continue
                msg = o.get("message") or {}
                u = msg.get("usage") if isinstance(msg, dict) else None
                if not isinstance(u, dict):
                    continue
                n = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                if n:
                    return n
            if window >= size:
                break
    return 0


def handoff_note(q, payload: dict) -> str:
    raw = q.field(q.read(q.QA / "QA.md"), HANDOFF_KEY)
    # "300.000" · "150000" · "200k" · "200 nghìn" / "200 ngàn" · "1,5 triệu" · "0 (tắt)" · "tắt"
    if re.match(r"\s*(?:tắt|off)\b", raw, re.I):
        return ""
    m = re.match(r"\s*(\d+(?:[.,]\d+)?)\s*(k|nghìn|ngàn|triệu)(?!\w)", raw, re.I)
    if m:
        limit = int(float(m.group(1).replace(",", ".")) * (1_000_000 if m.group(2).lower() == "triệu" else 1000))
    else:
        m = re.match(r"\s*(\d(?:[\d.,_ ]*\d)?)", raw)
        limit = int(re.sub(r"\D", "", m.group(1))) if m else HANDOFF_DEFAULT
    if 0 < limit < 10000:                            # ghi nhầm (vd "1,5k") → nhắc ở mọi tin nhắn; dùng mặc định
        limit = HANDOFF_DEFAULT
    if limit <= 0:
        return ""
    n = context_tokens(str(payload.get("transcript_path") or ""))
    if n < limit:
        return ""
    return (f"[qa-agent] Ngữ cảnh phiên ~{n // 1000} nghìn token (≥ ngưỡng {limit // 1000} nghìn — QA.md `{HANDOFF_KEY}`). "
            "Xong đơn vị việc đang làm thì bàn giao theo skill qa §6 (ghi TRANG-THAI 「Lượt đang chạy」, soát DECISIONS / BUGS) "
            "rồi nhắn người dùng gõ /clear; đang giữa đơn vị thì làm cho xong, không bỏ dở.")


def main() -> int:
    import qa_check as q                          # noqa: E402
    if not q.QA.is_dir():
        return 0
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", errors="replace"))
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    text = unicodedata.normalize("NFC", str(payload.get("prompt") or "")).casefold()
    hits = [p for p in PATTERNS if re.search(p, text)] if (q.QA / "LESSONS.md").is_file() else []
    if hits:
        print("[qa-agent] Tin nhắn này có thể là người dùng sửa cách làm hoặc nhắc luật. Nếu đúng vậy: làm theo, và ngay "
              "trong lượt này thêm một dòng `qa/LESSONS.md` (Loại `cách làm`, Bài học mở đầu bằng **tiêu đề ngắn in đậm** rồi viết "
              "thành việc cần làm khác đi, Nguồn: trích lời người dùng, Phạm vi áp nếu chỉ đúng cho một target/công đoạn, Trạng thái `mới`), rồi nói ra "
              "đã ghi. TRƯỚC khi ghi: chạy `qa_check.py lessons --like \"<ý chính>\"` — có bài giống / gần giống thì KHÔNG tự "
              "thêm hay gộp: báo người dùng bài định thêm + các bài cũ giống + đề xuất (thêm mới / gộp vào bài nào / chỉ là vi "
              "phạm bài cũ) rồi chờ quyết; không có bài giống → ghi ngay. Nếu đây là nhắc lại một luật đã có (bài cũ / quy trình) → "
              "ngoài ghi bài học, đề xuất phép kiểm bằng máy để lần sau không lặp (skill qa bai-hoc.md 「Lỗi lặp lần 2 → máy "
              "kiểm」). Không phải sửa lưng → bỏ qua nhắc này.")
    try:
        note = handoff_note(q, payload)
    except Exception:                               # log lạ / QA.md lạ → im lặng, không làm hỏng tin nhắn
        note = ""
    if note:
        print(note)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"hook_prompt.py: {e}", file=sys.stderr)
        sys.exit(0)
