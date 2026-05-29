#!/usr/bin/env python3
"""Export, index, list, search, and show Nanobot JSONL session archives as Markdown."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_OUT_DIR = Path("/root/.nanobot/workspace/session-records")
INDEX_NAME = "index.jsonl"

ROLE_LABELS = {
    "user": "用户",
    "assistant": "助手",
    "system": "系统",
    "tool": "工具",
    "function": "工具",
    "raw": "原始记录",
}

SECRET_PATTERNS = [
    re.compile(r"(?i)(api[_-]?key|token|secret|password|passwd|authorization)\s*[:=]\s*([^\s`'\"]+)")
]


def redact(text: str) -> str:
    for pat in SECRET_PATTERNS:
        text = pat.sub(lambda m: f"{m.group(1)}=[REDACTED]", text)
    return text


def normalize_content(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False, indent=2)


def parse_lines(session_path: Path, include_metadata: bool, do_redact: bool, from_time: str | None = None, after_marker: str | None = None, until_marker: str | None = None, until_time: str | None = None, from_time_inclusive: bool = False) -> tuple[list[dict[str, Any]], int, int]:
    raw_entries: list[dict[str, Any]] = []
    total = 0
    bad = 0
    with session_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line:
                continue
            total += 1
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                bad += 1
                raw_entries.append({"role": "raw", "content": line, "timestamp": None})
                continue
            if obj.get("_type") == "metadata" and not include_metadata:
                continue
            role = obj.get("role") or obj.get("_type") or "unknown"
            content = normalize_content(obj.get("content"))
            if not content and obj.get("tool_calls"):
                content = json.dumps(obj.get("tool_calls"), ensure_ascii=False, indent=2)
            if not content and include_metadata:
                content = json.dumps(obj, ensure_ascii=False, indent=2)
            if do_redact:
                content = redact(content)
            raw_entries.append({"role": role, "content": content, "timestamp": obj.get("timestamp") or obj.get("created_at")})

    entries = raw_entries
    if from_time:
        if from_time_inclusive:
            entries = [e for e in entries if str(e.get("timestamp") or "") >= from_time]
        else:
            entries = [e for e in entries if str(e.get("timestamp") or "") > from_time]
    if until_time:
        entries = [e for e in entries if str(e.get("timestamp") or "") < until_time]
    if after_marker:
        marker_index = None
        for i, e in enumerate(entries):
            if e.get("role") == "user" and after_marker in normalize_content(e.get("content")):
                marker_index = i
        if marker_index is not None:
            entries = entries[marker_index + 1 :]
    if until_marker:
        marker_index = None
        for i, e in enumerate(entries):
            if e.get("role") == "user" and until_marker in normalize_content(e.get("content")):
                marker_index = i
                break
        if marker_index is not None:
            entries = entries[:marker_index]
    return entries, total, bad


def find_last_user_marker_timestamp(session_path: Path, marker: str, include_metadata: bool = False) -> str | None:
    """Return timestamp of the last user message containing marker, if present."""
    last_ts = None
    with session_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("_type") == "metadata" and not include_metadata:
                continue
            role = obj.get("role") or obj.get("_type") or "unknown"
            if role != "user":
                continue
            content = normalize_content(obj.get("content"))
            if marker in content:
                last_ts = obj.get("timestamp") or obj.get("created_at")
    return str(last_ts) if last_ts else None


def read_first_metadata(session_path: Path) -> dict[str, Any]:
    try:
        with session_path.open("r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                obj = json.loads(line)
                if obj.get("_type") == "metadata":
                    return obj
                return {}
    except Exception:
        return {}
    return {}


def infer_channel_chat(session_path: Path) -> tuple[str, str]:
    meta = read_first_metadata(session_path)
    key = str(meta.get("key") or "")
    if ":" in key:
        channel, chat_id = key.split(":", 1)
        return safe_slug(channel), safe_slug(chat_id)
    stem = session_path.stem
    if "_" in stem:
        channel, chat_id = stem.split("_", 1)
        return safe_slug(channel), safe_slug(chat_id)
    return "session", safe_slug(stem)


def safe_slug(s: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]+", "-", s.strip())
    return s.strip("-_") or "unknown"


def safe_filename_title(s: str, max_len: int = 48) -> str:
    """Return a readable filename part, preserving Chinese when possible."""
    s = re.sub(r"[`*_#>\[\]{}()]+", "", s.strip())
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "-", s)
    s = re.sub(r"\s+", "-", s)
    s = re.sub(r"-+", "-", s).strip(".-_ ")
    return (s[:max_len].strip(".-_ ") or "session-record")


def timestamp_slug(value: str | None = None) -> str:
    if value:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})", value)
        if m:
            y, mo, d, h, mi, sec = m.groups()
            return f"{y}{mo}{d}-{h}{mi}{sec}"
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


def make_unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    for i in range(2, 1000):
        cand = path.with_name(f"{path.stem}-{i}{path.suffix}")
        if not cand.exists():
            return cand
    raise FileExistsError(f"cannot find unique path for {path}")


def default_out(session_path: Path, out_dir: Path, title: str | None = None) -> Path:
    stamp = timestamp_slug()
    channel, chat_id = infer_channel_chat(session_path)
    suffix = f"_{safe_filename_title(title)}" if title else ""
    return make_unique_path(out_dir / channel / chat_id / f"{stamp}{suffix}.md")


def live_out(session_path: Path, out_dir: Path, record_kind: str, start_time: str | None) -> Path:
    stamp = timestamp_slug(start_time)
    channel, chat_id = infer_channel_chat(session_path)
    kind = safe_slug(record_kind or "recording")
    return make_unique_path(out_dir / channel / chat_id / f"{stamp}_{kind}-live.md")


def central_title(entries: list[dict[str, Any]]) -> str:
    """Heuristically derive a central idea from recorded content for final names."""
    command_phrases = ["开始记录", "停止记录", "完整记录", "停止完整记录", "关闭完整记录"]
    candidates: list[str] = []
    for e in entries:
        if e.get("role") != "user":
            continue
        msg = re.sub(r"\s+", " ", normalize_content(e.get("content")).strip())
        if not msg:
            continue
        if any(p == msg or p in msg and len(msg) <= len(p) + 8 for p in command_phrases):
            continue
        msg = re.sub(r"^(好的|现在|请|帮我|你|我想|我要)", "", msg).strip(" ，。,.：:") or msg
        candidates.append(msg)
    if candidates:
        # Prefer a concise but informative user request.
        candidates.sort(key=lambda x: (12 <= len(x) <= 60, min(len(x), 80)), reverse=True)
        return candidates[0][:80]
    first = next((normalize_content(e.get("content")).strip() for e in entries if normalize_content(e.get("content")).strip()), "")
    return (re.sub(r"\s+", " ", first)[:80] or "会话记录")


def summarize_entries(entries: list[dict[str, Any]]) -> dict[str, Any]:
    user_msgs = [normalize_content(e.get("content")).strip() for e in entries if e.get("role") == "user"]
    assistant_count = sum(1 for e in entries if e.get("role") == "assistant")
    first_ts = next((e.get("timestamp") for e in entries if e.get("timestamp")), None)
    last_ts = next((e.get("timestamp") for e in reversed(entries) if e.get("timestamp")), None)
    title = central_title(entries)
    return {"title": title or "Untitled session", "first_timestamp": first_ts, "last_timestamp": last_ts, "user_messages": len(user_msgs), "assistant_messages": assistant_count}


def render_md(session_path: Path, entries: list[dict[str, Any]], total: int, bad: int, archive_id: str, title: str) -> str:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    summary = summarize_entries(entries)
    lines = [
        f"# {title}",
        "",
        f"- Archive ID: `{archive_id}`",
        f"- Source: `{session_path}`",
        f"- Exported at: `{now}`",
        f"- First message: `{summary.get('first_timestamp') or ''}`",
        f"- Last message: `{summary.get('last_timestamp') or ''}`",
        f"- JSONL lines scanned: `{total}`",
        f"- Conversation entries exported: `{len(entries)}`",
        f"- Malformed lines: `{bad}`",
        "",
        "---",
        "",
    ]
    for i, item in enumerate(entries, 1):
        role = str(item.get("role") or "unknown")
        label = ROLE_LABELS.get(role, role)
        ts = item.get("timestamp")
        heading = f"## {i}. {label}"
        if ts:
            heading += f" — {ts}"
        content = normalize_content(item.get("content")).strip()
        lines.extend([heading, "", content if content else "_(empty)_", ""])
    return "\n".join(lines).rstrip() + "\n"


def index_path(out_dir: Path) -> Path:
    return out_dir / INDEX_NAME


def load_index(out_dir: Path) -> list[dict[str, Any]]:
    p = index_path(out_dir)
    if not p.exists():
        return []
    rows: list[dict[str, Any]] = []
    with p.open("r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return rows


def write_index(out_dir: Path, rows: list[dict[str, Any]]) -> None:
    p = index_path(out_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(rows, key=lambda r: str(r.get("exported_at") or ""), reverse=True)
    with p.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def upsert_index(out_dir: Path, record: dict[str, Any]) -> None:
    rows = load_index(out_dir)
    rec_path = str(Path(str(record.get("path"))).expanduser().resolve())
    seen: set[tuple[str, str]] = set()
    cleaned: list[dict[str, Any]] = []
    for r in rows:
        r_path = str(Path(str(r.get("path"))).expanduser().resolve()) if r.get("path") else ""
        if r.get("archive_id") == record.get("archive_id") or r_path == rec_path:
            continue
        if r_path and not Path(r_path).exists():
            continue
        key = (str(r.get("archive_id")), r_path)
        if key in seen:
            continue
        seen.add(key)
        cleaned.append(r)
    cleaned.append(record)
    write_index(out_dir, cleaned)


def get_session_fingerprint(session_path: Path, include_metadata: bool = False) -> dict[str, Any]:
    """Return stable markers for the current logical session.

    Nanobot may reuse the same chat JSONL path for a new conversation. A live
    watcher should therefore bind to the first real conversation entry it saw;
    if that marker changes, the file has likely rolled over to a new session and
    the watcher must stop instead of silently recording the new session too.

    Important: size/mtime are observational metadata only. A running assistant
    can update the same JSONL through atomic replace, compaction, or delayed log
    writes. Treating file shrink alone as rollover caused full-session recording
    to finalize immediately after the user said “完整记录”, so it never captured
    later messages in that same logical session. Rollover detection should use
    stable first-entry identity; append/replace/shrink of the same first entry is
    still the same session.
    """
    stat = session_path.stat()
    first_role = None
    first_timestamp = None
    first_content_hash = None
    total_lines = 0
    with session_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\n")
            if not line:
                continue
            total_lines += 1
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                if first_role is None:
                    first_role = "raw"
                    first_timestamp = None
                    first_content_hash = hashlib.sha256(line.encode("utf-8", errors="replace")).hexdigest()
                continue
            if obj.get("_type") == "metadata" and not include_metadata:
                continue
            if first_role is None:
                first_role = obj.get("role") or obj.get("_type") or "unknown"
                first_timestamp = obj.get("timestamp") or obj.get("created_at")
                content = normalize_content(obj.get("content"))
                if not content and obj.get("tool_calls"):
                    content = json.dumps(obj.get("tool_calls"), ensure_ascii=False, sort_keys=True)
                first_content_hash = hashlib.sha256(content.encode("utf-8", errors="replace")).hexdigest()
    return {
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "first_role": first_role,
        "first_timestamp": first_timestamp,
        "first_content_hash": first_content_hash,
        "total_lines": total_lines,
    }


def fingerprint_rollover(initial: dict[str, Any], current: dict[str, Any]) -> bool:
    """Detect a logical-session rollover while allowing normal rewrites.

    Only stable first-entry identity is considered a rollover signal. File size
    may shrink during normal logging/rewrites and must not stop a live watcher.
    """
    # If the first real entry changed, the same path is now a different session.
    for key in ("first_role", "first_timestamp", "first_content_hash"):
        if current.get(key) != initial.get(key):
            return True
    return False


def clean_md_entry_content(text: str) -> str:
    text = text.strip()
    # Remove assistant/tool generated boilerplate and metadata-like lines that make poor titles.
    text = re.sub(r"^```.*?```$", "", text, flags=re.S | re.M).strip()
    text = re.sub(r"`[^`]{40,}`", "", text)
    text = re.sub(r"/root/\S+", "", text)
    return text


def finalize_archive(out_dir: Path, archive_id: str, final_title: str | None = None) -> Path:
    rows = load_index(out_dir)
    record = next((r for r in rows if r.get("archive_id") == archive_id), None)
    if record is None:
        raise FileNotFoundError(f"archive not found by id: {archive_id}")
    old_path = Path(str(record.get("path"))).expanduser().resolve()
    if not old_path.exists():
        raise FileNotFoundError(f"archive file not found: {old_path}")
    # Use the recorded content to derive the central idea unless caller provides one.
    text = old_path.read_text(encoding="utf-8", errors="ignore")
    pseudo_entries = []
    for m in re.finditer(r"^## \d+\. ([^—\n]+)(?: — [^\n]+)?\n\n(.*?)(?=\n## \d+\. |\Z)", text, re.S | re.M):
        label = m.group(1).strip()
        role = "user" if "用户" in label or label.lower() == "user" else "assistant"
        content = clean_md_entry_content(m.group(2))
        if content:
            pseudo_entries.append({"role": role, "content": content})
    title = final_title or central_title(pseudo_entries)
    first_ts = record.get("first_timestamp")
    stamp = timestamp_slug(str(first_ts) if first_ts else None)
    kind = safe_slug(str(record.get("record_kind") or "recording"))
    final_name = f"{stamp}_{kind}_{safe_filename_title(title)}.md"
    new_path = make_unique_path(old_path.with_name(final_name))
    if new_path != old_path:
        old_path.rename(new_path)
    new_archive_id = new_path.stem
    new_text = text
    new_text = re.sub(r"^- Archive ID: `[^`]*`", f"- Archive ID: `{new_archive_id}`", new_text, count=1, flags=re.M)
    if new_text.startswith("# "):
        new_text = re.sub(r"^# .*$", f"# {title}", new_text, count=1, flags=re.M)
    new_path.write_text(new_text, encoding="utf-8")
    record.update({
        "archive_id": new_archive_id,
        "title": title,
        "path": str(new_path),
        "finalized_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "final",
    })
    old_resolved = str(old_path)
    new_resolved = str(new_path)
    rows = [r for r in rows if r.get("archive_id") not in {archive_id, new_archive_id} and str(Path(str(r.get("path"))).expanduser().resolve()) not in {old_resolved, new_resolved}]
    rows.append(record)
    write_index(out_dir, rows)
    return new_path


def export_once(args: argparse.Namespace) -> Path:
    session_path = Path(args.session).expanduser().resolve()
    if not session_path.exists():
        raise FileNotFoundError(f"session log not found: {session_path}")
    out_dir = Path(args.out_dir).expanduser().resolve()
    if args.full_from_marker:
        marker_ts = find_last_user_marker_timestamp(session_path, args.full_from_marker, args.include_metadata)
        if marker_ts:
            if not args.from_time:
                args.from_time = marker_ts
            args.from_time_inclusive = True
    entries, total, bad = parse_lines(session_path, args.include_metadata, not args.no_redact, args.from_time, args.after_marker, args.until_marker, args.until_time, args.from_time_inclusive)
    summary = summarize_entries(entries)
    title = args.title or summary["title"]
    if args.out:
        out_path = Path(args.out).expanduser().resolve()
    elif args.live_name:
        out_path = live_out(session_path, out_dir, args.record_kind, summary.get("first_timestamp"))
    else:
        out_path = default_out(session_path, out_dir, args.title or summary["title"])
    out_path.parent.mkdir(parents=True, exist_ok=True)
    archive_id = args.id or out_path.stem
    args.id = archive_id
    args.out = str(out_path)
    out_path.write_text(render_md(session_path, entries, total, bad, archive_id, title), encoding="utf-8")
    channel, chat_id = infer_channel_chat(session_path)
    record = {
        "archive_id": archive_id,
        "title": title,
        "path": str(out_path),
        "source": str(session_path),
        "channel": channel,
        "chat_id": chat_id,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "first_timestamp": summary.get("first_timestamp"),
        "last_timestamp": summary.get("last_timestamp"),
        "entries": len(entries),
        "user_messages": summary.get("user_messages"),
        "assistant_messages": summary.get("assistant_messages"),
        "record_kind": args.record_kind,
        "status": "live" if args.watch else "final",
    }
    upsert_index(out_dir, record)
    return out_path


def finalize_latest(out_dir: Path, record_kind: str | None = None, channel: str | None = None, chat_id: str | None = None, title: str | None = None) -> Path:
    rows = load_index(out_dir)
    candidates = []
    for r in rows:
        if r.get("status") != "live":
            continue
        if record_kind and r.get("record_kind") != record_kind:
            continue
        if channel and r.get("channel") != channel:
            continue
        if chat_id and r.get("chat_id") != chat_id:
            continue
        p = Path(str(r.get("path", ""))).expanduser()
        if p.exists():
            candidates.append(r)
    if not candidates:
        raise FileNotFoundError("no matching live archive found")
    candidates.sort(key=lambda r: str(r.get("exported_at") or ""), reverse=True)
    return finalize_archive(out_dir, str(candidates[0].get("archive_id")), title)


def print_list(args: argparse.Namespace) -> int:
    rows = load_index(Path(args.out_dir).expanduser().resolve())
    if args.channel:
        rows = [r for r in rows if r.get("channel") == args.channel]
    if args.chat_id:
        rows = [r for r in rows if str(r.get("chat_id")) == str(args.chat_id)]
    if not rows:
        print("No archived sessions found.")
        return 0
    for r in rows[: args.limit]:
        print(f"{r.get('archive_id')} | {r.get('exported_at')} | {r.get('channel')}:{r.get('chat_id')} | {r.get('entries')} entries | {r.get('title')} | {r.get('path')}")
    return 0


def search_records(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir).expanduser().resolve()
    rows = load_index(out_dir)
    q = args.query.lower()
    matches: list[dict[str, Any]] = []
    for r in rows:
        hay = " ".join(str(r.get(k) or "") for k in ["archive_id", "title", "path", "source", "channel", "chat_id"]).lower()
        text_hit = q in hay
        if not text_hit:
            try:
                text_hit = q in Path(str(r.get("path"))).read_text(encoding="utf-8", errors="ignore").lower()
            except Exception:
                text_hit = False
        if text_hit:
            matches.append(r)
    for r in matches[: args.limit]:
        print(f"{r.get('archive_id')} | {r.get('exported_at')} | {r.get('title')} | {r.get('path')}")
    if not matches:
        print("No matches.")
    return 0


def resolve_record(out_dir: Path, ident: str) -> Path:
    rows = load_index(out_dir)
    for r in rows:
        if ident in {str(r.get("archive_id")), str(r.get("path")), Path(str(r.get("path"))).name}:
            return Path(str(r.get("path"))).expanduser().resolve()
    p = Path(ident).expanduser().resolve()
    if p.exists():
        return p
    raise FileNotFoundError(f"archive not found by id/path: {ident}")


def show_record(args: argparse.Namespace) -> int:
    p = resolve_record(Path(args.out_dir).expanduser().resolve(), args.id)
    text = p.read_text(encoding="utf-8", errors="ignore")
    if args.lines and args.lines > 0:
        text = "\n".join(text.splitlines()[: args.lines]) + "\n"
    print(text, end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Manage Nanobot session Markdown archives")
    sub = parser.add_subparsers(dest="command")

    exp = sub.add_parser("export", help="Export one JSONL session to Markdown and update the index")
    exp.add_argument("--session", required=True, help="Path to session JSONL file")
    exp.add_argument("--out", help="Exact Markdown output path")
    exp.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR), help="Archive root directory")
    exp.add_argument("--id", help="Stable archive id; defaults to output stem")
    exp.add_argument("--title", help="Human-readable title; defaults to first user message")
    exp.add_argument("--include-metadata", action="store_true", help="Include metadata records")
    exp.add_argument("--no-redact", action="store_true", help="Disable basic secret redaction")
    exp.add_argument("--from-time", help="Only export entries with timestamp lexically later than this ISO timestamp")
    exp.add_argument("--from-time-inclusive", action="store_true", help="With --from-time, include entries whose timestamp equals the boundary")
    exp.add_argument("--after-marker", help="Only export entries after the last user message containing this marker text, e.g. 开始记录")
    exp.add_argument("--full-from-marker", help="For full recording inside a reused chat log, start at the last user message containing this marker and include that marker, e.g. 完整记录")
    exp.add_argument("--until-time", help="Only export entries with timestamp lexically earlier than this ISO timestamp")
    exp.add_argument("--until-marker", help="Stop exporting before the first user message containing this marker text after filtering, e.g. 停止记录")
    exp.add_argument("--watch", action="store_true", help="Continuously rewrite the Markdown file when source changes")
    exp.add_argument("--interval", type=float, default=5.0, help="Watch polling interval seconds")
    exp.add_argument("--stop-on-rollover", action="store_true", help="In watch mode, stop when the session file appears to have rolled over to a new logical session")
    exp.add_argument("--live-name", action="store_true", help="When --out is omitted, create a unique live filename from the recording start timestamp")
    exp.add_argument("--record-kind", default="recording", help="Recording kind used in unique live/final filenames, e.g. full or partial")
    exp.add_argument("--finalize-on-exit", action="store_true", help="When watch mode exits by rollover/interrupt, rename the live file using a central-idea title and update the index")

    fin = sub.add_parser("finalize", help="Rename a live archive using its central idea and update the index")
    fin.add_argument("id", help="Archive id to finalize")
    fin.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    fin.add_argument("--title", help="Optional final title override")

    fin_latest = sub.add_parser("finalize-latest", help="Finalize the latest matching live archive")
    fin_latest.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    fin_latest.add_argument("--record-kind", choices=["full", "partial", "recording"], help="Filter by recording kind")
    fin_latest.add_argument("--channel", help="Filter by channel")
    fin_latest.add_argument("--chat-id", help="Filter by chat id")
    fin_latest.add_argument("--title", help="Optional final title override")

    ls = sub.add_parser("list", help="List archived sessions from the index")
    ls.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    ls.add_argument("--channel")
    ls.add_argument("--chat-id")
    ls.add_argument("--limit", type=int, default=50)

    srch = sub.add_parser("search", help="Search archived sessions by id/title/path/content")
    srch.add_argument("query")
    srch.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    srch.add_argument("--limit", type=int, default=20)

    show = sub.add_parser("show", help="Print an archive by id, file name, or path")
    show.add_argument("id")
    show.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    show.add_argument("--lines", type=int, default=0, help="Only print first N lines")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    # Backward compatibility: allow old style with --session and no subcommand.
    if args.command is None and "--session" in sys.argv:
        argv = [sys.argv[0], "export"] + sys.argv[1:]
        args = build_parser().parse_args(argv[1:])
    elif args.command is None:
        parser.print_help()
        return 2

    try:
        if args.command == "export":
            if args.watch and not args.out and not args.live_name:
                parser.error("export --watch requires --out or --live-name so the same live file is updated")
            if not args.watch:
                out = export_once(args)
                print(out)
                return 0
            last_mtime_ns = None
            last_size = None
            watch_path = Path(args.session).expanduser().resolve()
            initial_fingerprint = get_session_fingerprint(watch_path, args.include_metadata) if args.stop_on_rollover else None
            while True:
                path = Path(args.session).expanduser().resolve()
                if args.stop_on_rollover and initial_fingerprint is not None:
                    current_fingerprint = get_session_fingerprint(path, args.include_metadata)
                    if fingerprint_rollover(initial_fingerprint, current_fingerprint):
                        if args.finalize_on_exit and args.id:
                            final_path = finalize_archive(Path(args.out_dir).expanduser().resolve(), args.id)
                            print(f"session rollover detected; finalized archive at {final_path}; watcher exiting", flush=True)
                        else:
                            print(f"session rollover detected; final archive kept at {args.out}; watcher exiting", flush=True)
                        return 0
                stat = path.stat() if path.exists() else None
                mtime_ns = stat.st_mtime_ns if stat else None
                size = stat.st_size if stat else None
                if mtime_ns != last_mtime_ns or size != last_size:
                    out = export_once(args)
                    print(f"updated {out}", flush=True)
                    last_mtime_ns = mtime_ns
                    last_size = size
                time.sleep(args.interval)
        if args.command == "finalize":
            print(finalize_archive(Path(args.out_dir).expanduser().resolve(), args.id, args.title))
            return 0
        if args.command == "finalize-latest":
            print(finalize_latest(Path(args.out_dir).expanduser().resolve(), args.record_kind, args.channel, args.chat_id, args.title))
            return 0
        if args.command == "list":
            return print_list(args)
        if args.command == "search":
            return search_records(args)
        if args.command == "show":
            return show_record(args)
        parser.print_help()
        return 2
    except KeyboardInterrupt:
        if getattr(args, "command", None) == "export" and getattr(args, "finalize_on_exit", False) and getattr(args, "id", None):
            try:
                final_path = finalize_archive(Path(args.out_dir).expanduser().resolve(), args.id)
                print(f"finalized archive at {final_path}", flush=True)
                return 0
            except Exception as e:
                print(f"error finalizing archive: {e}", file=sys.stderr)
        return 130
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
