#!/usr/bin/env python3
"""AI가 나에게 묻거나 일을 맡기기 전에 한 번 되묻게 하는 훅 (Claude Code·Codex 공용).

- Stop: AI 응답이 끝날 때 마지막 응답을 본다. 「사용자 할 일」 줄(없음 제외), 「~해 주세요」 꼴 부탁,
  NEED_USER 표식이 있으면 그 턴을 한 번 막고 점검표를 돌려준다. 같은 턴에는 한 번만 막는다.
- PreToolUse(AskUserQuestion): Claude Code가 질문 창을 띄우기 직전, 같은 질문의 첫 호출만 막는다.
- 어떤 오류든 통과시킨다. 훅이 고장 나도 AI 작업은 멈추지 않는다.
"""
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

# ── 내 상황에 맞게 고치는 곳 ──────────────────────────────────────────────
# AI가 나를 부르는 말. CLAUDE.md·AGENTS.md에 쓴 호칭과 맞춘다.
WHO = r"(?:사용자|오너)"

# 막을 때 AI에게 돌려주는 점검표. 내 환경에서 AI가 스스로 할 수 있는 일을 구체적으로 적을수록 잘 듣는다.
CHECKLIST = (
    "① 이 일이 정말 사용자만 할 수 있나 — 사용자 몫은 결정, 새 승인, 비용, 외부 공개, "
    "삭제, 배포, 운영 데이터 변경, 2단계 인증·CAPTCHA 같은 본인 인증뿐이다. 접속, 자료 찾기, 명령 실행, 화면 확인은 사용자 몫이 아니다. "
    "② 내가 쓸 수 있는 경로를 실제로 시도했나 — 터미널 명령, SSH, 저장소의 문서·설정·로그, 이전 대화. "
    "③ 하위 에이전트의 「사람만 된다·권한 없다」 주장을 직접 재 보지 않고 옮기지 않았나. "
    "④ 이미 받은 승인이나 이전 결정으로 답이 나오지 않나. "
    "⑤ 질문이라면 추천 답과 근거 한 줄이 있고, 바로 답할 수 있게 쉽게 썼나."
)
# ────────────────────────────────────────────────────────────────────────

CACHE = Path.home() / ".cache" / "ask-gate"
KEEP_SECONDS = 3 * 24 * 3600

USER_TASK = re.compile(WHO + r"\s*(?:가|께서|님이|님)?\s*(?:의\s*)?(?:하실|할)\s*일")
NONE_WORD = re.compile(r"없(?:음|습니다|다|어요|네요)|없고|없으며|해당\s*없")
REMIND = re.compile(r"(?:앞서|이미|아까|위에서)\s*(?:올린|드린|여쭌|물은)|다시\s*알림|재알림")
NEED_USER = re.compile(r"\b[A-Z][A-Z0-9_]*_NEED_USER\b")
PLEASE = re.compile(
    r"(?:정해|답해|알려|눌러|확인해|승인해|허락해|로그인해|실행해|입력해|골라|선택해|결정해|켜|꺼|열어|보내)\s*"
    r"주(?:세요|시겠어요|시겠습니까|실\s*수\s*있|시면)"
)


def _strip_quoted(text):
    """남에게 보낼 문안·인용·코드는 나에게 하는 말이 아니다."""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`[^`\n]*`", " ", text)
    text = re.sub(r"「[^」]*」", " ", text)
    text = re.sub(r"“[^”]*”|\"[^\"\n]*\"", " ", text)
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith(">"))


def find_asks(message):
    found = [("need_user", m.group(0)) for m in NEED_USER.finditer(message or "")]
    for line in _strip_quoted(message or "").splitlines():
        s = line.strip()
        if not s or REMIND.search(s):
            continue
        if USER_TASK.search(s) and not NONE_WORD.search(s):
            found.append(("user_task", s))
        elif PLEASE.search(s):
            found.append(("please", s))
    return found


def _norm(s):
    return re.sub(r"\s+", " ", re.sub(r"\*\*|__", "", s)).strip()


def _cache_file(session):
    return CACHE / (re.sub(r"[^A-Za-z0-9_.-]", "_", session or "nosession")[:120] + ".json")


def _load(session):
    try:
        return json.loads(_cache_file(session).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(session, data):
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        now = time.time()
        for p in CACHE.glob("*.json"):
            if now - p.stat().st_mtime > KEEP_SECONDS:
                p.unlink(missing_ok=True)
        tmp = _cache_file(session).with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _cache_file(session))
    except OSError:
        pass


def _last_message_from_transcript(path):
    """last_assistant_message가 없을 때만 쓴다 — 대화 기록(JSONL) 끝에서 마지막 AI 글을 찾는다."""
    try:
        with open(os.path.expanduser(path), "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 400000))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError):
        return ""
    for raw in reversed(lines):
        try:
            rec = json.loads(raw)
        except ValueError:
            continue
        if rec.get("type") != "assistant":
            if rec.get("type") == "user" and not rec.get("toolUseResult") and isinstance(
                    (rec.get("message") or {}).get("content"), str):
                return ""  # 사용자의 새 말 뒤로는 AI 글이 없다
            continue
        parts = (rec.get("message") or {}).get("content") or []
        texts = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("type") == "text"]
        if texts:
            return "\n".join(texts)
    return ""


def on_stop(event):
    if event.get("stop_hook_active"):  # 이미 한 번 막은 턴이면 통과(무한 반복 방지)
        return {}
    msg = event.get("last_assistant_message")
    if msg is None:
        msg = _last_message_from_transcript(event.get("transcript_path"))
    asks = find_asks(msg or "")
    if not asks:
        return {}
    session = event.get("session_id") or ""
    seen = _load(session)
    key = hashlib.sha256("\n".join(sorted(_norm(s) for _, s in asks)).encode()).hexdigest()[:16]
    if key in seen.get("stop", []):  # 같은 부탁은 같은 세션에서 다시 막지 않는다
        return {}
    seen["stop"] = (seen.get("stop", []) + [key])[-50:]
    _save(session, seen)
    head = "; ".join(_norm(s)[:80] for _, s in asks[:3])
    reason = (
        "[사용자에게 묻기 전 점검 — ask-gate, 한 번만 돈다] 방금 응답에 사용자에게 묻거나 맡기는 문장이 있다: "
        + head + " … 보내기 전에 다음을 실제로 확인하라. " + CHECKLIST + " "
        "스스로 풀 수 있는 것이 있으면 지금 해결하고 고친 짧은 정정만 써라. "
        "점검 뒤에도 그대로 사용자 몫이면 아무 글도 쓰지 말고 끝내라 — 앞 응답이 이미 보였다."
    )
    return {"decision": "block", "reason": reason}


def on_pre_tool(event):
    if event.get("tool_name") != "AskUserQuestion":
        return {}
    session = event.get("session_id") or ""
    q = json.dumps(event.get("tool_input") or {}, ensure_ascii=False, sort_keys=True)
    key = hashlib.sha256(q.encode()).hexdigest()[:16]
    seen = _load(session)
    if key in seen.get("ask", []):
        return {}
    seen["ask"] = (seen.get("ask", []) + [key])[-50:]
    _save(session, seen)
    reason = ("[사용자에게 묻기 전 점검 — ask-gate] 이 질문을 보내기 전에 확인하라. " + CHECKLIST +
              " 스스로 풀 수 있으면 묻지 말고 진행하라. 정말 사용자 몫이면 같은 질문을 그대로 다시 부르면 통과한다.")
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                   "permissionDecisionReason": reason}}


def main():
    try:
        event = json.loads(sys.stdin.read(4000001) or "{}")
        name = event.get("hook_event_name")
        out = on_stop(event) if name == "Stop" else on_pre_tool(event) if name == "PreToolUse" else {}
    except Exception:  # noqa: BLE001 — 훅 고장이 AI 작업을 막지 않는다
        out = {}
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
