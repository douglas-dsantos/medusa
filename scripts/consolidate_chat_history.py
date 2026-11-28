#!/usr/bin/env python3
"""Consolidate ChatGPT project history and Antigravity milestones into docs/history."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import html
import json
from pathlib import Path
import re
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "docs" / "history"

PRIVATE_CHAT_RECORDS: list[dict[str, Any]] = [
    {
        "slot": "chat_00_base",
        "title": "Informações sobre chimpanzé fêmea",
        "private_url": None,
        "observed_milestone": "MEDUSA V3.3.2 — Longitudinal Statistical Foundation (preceding continuation header)",
        "next_planned": "MEDUSA V3.3.3 — Mechanistic Modeling Foundation",
    },
    {
        "slot": "chat_01",
        "title": "Informações sobre chimpanzé fêmea (1)",
        "private_url": None,
        "observed_milestone": "MEDUSA V3.9.0 — External Reference Adapters & Versioned Source Synchronization",
        "next_planned": "MEDUSA V4.0.0",
    },
    {
        "slot": "chat_02",
        "title": "Informações sobre chimpanzé fêmea (2)",
        "private_url": None,
        "observed_milestone": "MEDUSA V4.18.0 — Synthesis Input Package & Preflight Validation",
        "next_planned": "MEDUSA V4.19.0",
    },
    {
        "slot": "chat_03",
        "title": "Informações sobre chimpanzé fêmea (3)",
        "private_url": None,
        "observed_milestone": "MEDUSA V4.27.0",
        "next_planned": "MEDUSA V4.28.0",
    },
    {
        "slot": "chat_04",
        "title": "Informações sobre chimpanzé fêmea (4)",
        "private_url": None,
        "observed_milestone": "MEDUSA V4.35.0",
        "next_planned": "MEDUSA V4.36.0",
    },
    {
        "slot": "chat_05",
        "title": "Informações sobre chimpanzé fêmea (5)",
        "private_url": None,
        "observed_milestone": "MEDUSA V4.84.0–V4.93.0 — Specific Mechanism Research Credibility Gate",
        "next_planned": "MEDUSA V4.94.0",
    },
    {
        "slot": "chat_06",
        "title": "Informações sobre chimpanzé fêmea (6)",
        "private_url": None,
        "observed_milestone": "MEDUSA V5.73.0 — audit and consolidation (flagged V4.64–V4.93 archive/doc gap)",
        "next_planned": "Recover V4.84–V4.93 and consolidate on V4.93 base",
    },
    {
        "slot": "chat_07",
        "title": "Informações sobre chimpanzé fêmea (7)",
        "private_url": None,
        "observed_milestone": "MEDUSA V4.93 RI4 OPS1 — Complete Operational Distribution & Source Code",
        "next_planned": "GSE134986 preflight, micromamba setup, FASTQ download & Salmon/DESeq2 execution",
    },
    {
        "slot": "chat_08",
        "title": "Informações sobre chimpanzé fêmea (8)",
        "private_url": None,
        "share_url": "https://chatgpt.com/share/6af77cae-61e8-83e9-ad9e-7aa6489a6a6d",
        "observed_milestone": "MEDUSA V4.93 RI4 OPS1 split archive guidance & request for full conversations.json history",
        "next_planned": "Full GSE134986 execution, multi-contrast RI5 audit & RI6 empirical ingestion",
    },
]

SUPPLIED_SHARE_URLS: list[dict[str, Any]] = [
    {
        "share_id": "6af77cae-61e8-83e9-ad9e-7aa6489a6a6d",
        "url": "https://chatgpt.com/share/6af77cae-61e8-83e9-ad9e-7aa6489a6a6d",
        "mapped_slot": "chat_08",
        "status": "retrieved_verbatim",
        "notes": "Retrieved in full; title confirmed as 'Informações sobre chimpanzé fêmea (8)'.",
    },
    {
        "share_id": "6af77df9-afe8-83e9-b09a-61f2be31af2d",
        "url": "https://chatgpt.com/share/6af77df9-afe8-83e9-b09a-61f2be31af2d",
        "mapped_slot": None,
        "status": "blocked_cloudflare_challenge_platform",
        "notes": "Probed via agent-browser and halted immediately when Cloudflare ['challenge-platform'] was detected.",
    },
    {
        "share_id": "6af77e0d-e8c4-83e8-9c87-832d84a30afd",
        "url": "https://chatgpt.com/share/6af77e0d-e8c4-83e8-9c87-832d84a30afd",
        "mapped_slot": None,
        "status": "not_probed_after_challenge_platform_block",
        "notes": "Submitted twice by user; not probed after anti-bot challenge block on peer share URL.",
    },
    {
        "share_id": "6af77e65-5fa4-83e8-b2b8-398110b475e8",
        "url": "https://chatgpt.com/share/6af77e65-5fa4-83e8-b2b8-398110b475e8",
        "mapped_slot": None,
        "status": "not_probed_after_challenge_platform_block",
        "notes": "Pending user OpenAI conversations.json export or manual browser save.",
    },
    {
        "share_id": "6af77e87-ba78-83e8-899c-6d206eab1c8d",
        "url": "https://chatgpt.com/share/6af77e87-ba78-83e8-899c-6d206eab1c8d",
        "mapped_slot": None,
        "status": "not_probed_after_challenge_platform_block",
        "notes": "Pending user OpenAI conversations.json export or manual browser save.",
    },
    {
        "share_id": "6af77ec9-cdcc-83e9-9234-88c467abeac4",
        "url": "https://chatgpt.com/share/6af77ec9-cdcc-83e9-9234-88c467abeac4",
        "mapped_slot": None,
        "status": "not_probed_after_challenge_platform_block",
        "notes": "Pending user OpenAI conversations.json export or manual browser save.",
    },
    {
        "share_id": "6af77ee0-c8dc-83e9-9258-f868b659f79a",
        "url": "https://chatgpt.com/share/6af77ee0-c8dc-83e9-9258-f868b659f79a",
        "mapped_slot": None,
        "status": "not_probed_after_challenge_platform_block",
        "notes": "Pending user OpenAI conversations.json export or manual browser save.",
    },
    {
        "share_id": "6af77f02-0a6c-83e9-881e-4bea8053c613",
        "url": "https://chatgpt.com/share/6af77f02-0a6c-83e9-881e-4bea8053c613",
        "mapped_slot": None,
        "status": "not_probed_after_challenge_platform_block",
        "notes": "Pending user OpenAI conversations.json export or manual browser save.",
    },
    {
        "share_id": "6af77f1a-4734-83ea-8a75-8e61b99fb658",
        "url": "https://chatgpt.com/share/6af77f1a-4734-83ea-8a75-8e61b99fb658",
        "mapped_slot": None,
        "status": "not_probed_after_challenge_platform_block",
        "notes": "Pending user OpenAI conversations.json export or manual browser save.",
    },
]

WORKSPACE_CONTINUATION_MILESTONES: list[dict[str, str]] = [
    {
        "release": "4.93.0-RI4 (Executed Empirical Run)",
        "summary": (
            "Downloaded PRJNA555779/GSE134986 FASTQs, indexed Ensembl 97 human transcriptome, executed Salmon 0.14.1, "
            "tximport 1.8.0, and R 3.5.1 / DESeq2 1.20.0 across 28 samples (5 pairwise contrasts + 3 factorial interaction contrasts)."
        ),
    },
    {
        "release": "4.94.0-RI5",
        "summary": (
            "Added opt-in multi-contrast ORA, perturbation attenuation directional checks, "
            "and append-only TranscriptomicsInterpretiveAudit linking RNA-seq contrasts with coupled MQC-mtUPR ODE runs."
        ),
    },
    {
        "release": "4.95.0-RI6",
        "summary": (
            "Consolidated retrieved ChatGPT history, added opt-in allow_unmatched_differential_gene_ids for real GSE134986 DE tables, "
            "added coupled MQC-mtUPR-ISR paired perturbation-probe endpoint, built GSE134986_MULTI_CONTRAST_RI5_BUNDLE.zip, "
            "and executed real end-to-end API ingestion + 3 perturbation interpretive audits."
        ),
    },
]


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    return cleaned[:64] or "conversation"


def _extract_openai_node_text(message: dict[str, Any] | None) -> str:
    if not isinstance(message, dict):
        return ""
    content = message.get("content")
    if not isinstance(content, dict):
        return ""
    parts = content.get("parts")
    if isinstance(parts, list):
        rendered: list[str] = []
        for part in parts:
            if isinstance(part, str):
                rendered.append(part)
            elif isinstance(part, dict) and isinstance(part.get("text"), str):
                rendered.append(part["text"])
        return "\n".join(p for p in rendered if p).strip()
    text = content.get("text")
    return text.strip() if isinstance(text, str) else ""


def extract_openai_conversation_messages(conversation: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract ordered visible messages along the active branch of an OpenAI conversations.json record."""
    mapping = conversation.get("mapping")
    if not isinstance(mapping, dict):
        return []
    current_node = conversation.get("current_node")
    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    cursor = current_node if isinstance(current_node, str) and current_node in mapping else None
    while cursor and cursor not in seen:
        seen.add(cursor)
        node = mapping.get(cursor)
        if isinstance(node, dict):
            chain.append(node)
            parent = node.get("parent")
            cursor = parent if isinstance(parent, str) else None
        else:
            break
    chain.reverse()
    if not chain:
        chain = [node for node in mapping.values() if isinstance(node, dict)]
    messages: list[dict[str, Any]] = []
    for node in chain:
        msg = node.get("message")
        if not isinstance(msg, dict):
            continue
        author = msg.get("author") if isinstance(msg.get("author"), dict) else {}
        role = str(author.get("role") or "unknown")
        metadata = msg.get("metadata") if isinstance(msg.get("metadata"), dict) else {}
        if metadata.get("is_visually_hidden_from_conversation"):
            continue
        text = _extract_openai_node_text(msg)
        if not text:
            continue
        messages.append(
            {
                "id": str(msg.get("id") or node.get("id") or len(messages) + 1),
                "role": role,
                "create_time": msg.get("create_time"),
                "text": text,
            }
        )
    return messages


def parse_conversations_json(
    conversations_json_path: Path,
    *,
    include_all: bool = False,
) -> list[dict[str, Any]]:
    """Load an OpenAI conversations.json export and extract matching project chats."""
    payload = json.loads(conversations_json_path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("conversations.json must be a JSON array of conversation objects")
    extracted: list[dict[str, Any]] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "")
        conv_id = str(item.get("conversation_id") or item.get("id") or "")
        matches_project = (
            "chimpanzé fêmea" in title.lower()
            or "chimpanze femea" in title.lower()
            or "medusa" in title.lower()
            or any(rec.get("private_url", "").endswith(conv_id) for rec in PRIVATE_CHAT_RECORDS if rec.get("private_url") and conv_id)
        )
        if not include_all and not matches_project:
            continue
        messages = extract_openai_conversation_messages(item)
        extracted.append(
            {
                "title": title or conv_id or "Untitled Conversation",
                "conversation_id": conv_id,
                "create_time": item.get("create_time"),
                "update_time": item.get("update_time"),
                "message_count": len(messages),
                "messages": messages,
            }
        )
    extracted.sort(key=lambda row: (row.get("create_time") or 0.0, row["title"]))
    return extracted


def _strip_html(raw_html: str) -> str:
    text = re.sub(r"(?is)<(script|style|noscript)[^>]*>.*?</\1>", "\n", raw_html)
    text = re.sub(r"(?i)</?(p|div|li|br|h1|h2|h3|h4|tr|article|section)[^>]*>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def ingest_saved_chat_files(html_dir: Path) -> list[dict[str, Any]]:
    """Read locally saved .txt, .md, or .html chat exports from a directory."""
    records: list[dict[str, Any]] = []
    for path in sorted(html_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() not in {".html", ".htm", ".txt", ".md"}:
            continue
        raw = path.read_text(encoding="utf-8", errors="replace")
        text = _strip_html(raw) if path.suffix.lower() in {".html", ".htm"} else raw.strip()
        records.append(
            {
                "source_file": str(path),
                "filename": path.name,
                "sha256": _sha256_text(text),
                "char_count": len(text),
                "text": text,
            }
        )
    return records


def _format_chat_markdown(
    *,
    title: str,
    source_url: str | None,
    conversation_id: str | None,
    status: str,
    body_text: str | None = None,
    messages: list[dict[str, Any]] | None = None,
) -> str:
    lines = [f"# {title}", ""]
    if source_url:
        lines.append(f"- Source URL: {source_url}")
    if conversation_id:
        lines.append(f"- Conversation ID: `{conversation_id}`")
    lines.append(f"- Status: `{status}`")
    lines.append("")
    if messages is not None:
        lines.append(f"## Transcript ({len(messages)} messages)")
        lines.append("")
        for idx, msg in enumerate(messages, 1):
            lines.append(f"### {idx}. {msg['role']}")
            lines.append("")
            lines.append(msg["text"])
            lines.append("")
    elif body_text is not None:
        lines.append("## Verbatim Extracted Text")
        lines.append("")
        lines.append("```text")
        lines.append(body_text.rstrip())
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def _render_index_markdown(index_payload: dict[str, Any]) -> str:
    lines = [
        "# MEDUSA Project Evolution & Chat History Index",
        "",
        f"Generated at: `{index_payload['generated_at']}`",
        "",
        "## Honest Retrieval & Coverage Boundary",
        "",
        f"- Total project conversations cataloged: **{len(index_payload['conversations'])}** (`chat_00_base` through `chat_08`)",
        f"- Verbatim transcript currently on disk: **{index_payload['summary']['retrieved_verbatim_count']}** (`chat_08` via shared snapshot `6af77cae-61e8-83e9-ad9e-7aa6489a6a6d`)",
        f"- Conversations ingested from OpenAI `conversations.json`: **{index_payload['summary']['ingested_from_conversations_json_count']}**",
        f"- Saved browser files ingested from `--html-dir`: **{index_payload['summary']['ingested_from_html_dir_count']}**",
        "- Remaining unretrieved `/share/...` links (`7` distinct URLs across 8 submitted links, with `6af77e0d-e8c4-83e8-9c87-832d84a30afd` pasted twice) were **not** auto-fetched after Cloudflare `challenge-platform` blocked link #2. They are cataloged without fabricated transcripts.",
        "",
        "## Chronological ChatGPT Conversations (Base -> 8)",
        "",
        "| Slot | Title | Retrieval Status | Observed Milestone / Boundary | Private / Share Reference |",
        "| --- | --- | --- | --- | --- |",
    ]
    for conv in index_payload["conversations"]:
        ref = conv.get("share_url") or conv.get("private_url") or "n/a"
        lines.append(
            f"| `{conv['slot']}` | {conv['title']} | `{conv['retrieval_status']}` | "
            f"{conv['observed_milestone']} | {ref} |"
        )

    lines.extend(["", "## Supplied Public Share URLs", "", "| Share ID | Status | Mapped Slot | Notes |", "| --- | --- | --- | --- |"])
    for share in index_payload["supplied_share_urls"]:
        lines.append(
            f"| `{share['share_id']}` | `{share['status']}` | `{share.get('mapped_slot') or 'unverified_due_to_antibot'}` | {share['notes']} |"
        )

    lines.extend(["", "## Antigravity Local Continuation Milestones", ""])
    for item in index_payload["workspace_continuation"]:
        lines.append(f"- **{item['release']}**: {item['summary']}")

    lines.extend(
        [
            "",
            "## Importing Chats 00–07 Without Bypassing Cloudflare",
            "",
            "Export your ChatGPT history (`Settings -> Data controls -> Export data`) or save each thread manually from an authenticated browser session, then run:",
            "",
            "```bash",
            "python scripts/consolidate_chat_history.py --conversations-json /path/to/conversations.json",
            "# or, for manually saved .html/.txt files:",
            "python scripts/consolidate_chat_history.py --html-dir /path/to/saved_chats/",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def consolidate_history(
    *,
    output_dir: Path,
    share8_json: Path | None = None,
    share_index_json: Path | None = None,
    conversations_json: Path | None = None,
    html_dir: Path | None = None,
    include_all_conversations: bool = False,
) -> dict[str, Any]:
    """Build docs/history artifacts cleanly without inventing unretrieved transcripts."""
    output_dir.mkdir(parents=True, exist_ok=True)
    conversations = [dict(rec) for rec in PRIVATE_CHAT_RECORDS]
    for conv in conversations:
        conv["retrieval_status"] = "milestone_summary_only_from_user_prompt"
        conv["artifact_files"] = []

    share8_target_json = output_dir / "chat_08_verbatim.json"
    share8_target_md = output_dir / "CHAT_08_VERBATIM.md"
    if share8_json and share8_json.exists():
        raw_share8 = json.loads(share8_json.read_text(encoding="utf-8"))
        main_text = str(raw_share8.get("mainText") or "")
        share8_payload = {
            "slot": "chat_08",
            "title": raw_share8.get("title") or "Informações sobre chimpanzé fêmea (8)",
            "share_url": raw_share8.get("url") or conversations[-1]["share_url"],
            "main_text_chars": len(main_text),
            "sha256": _sha256_text(main_text),
            "mainText": main_text,
        }
        share8_target_json.write_text(json.dumps(share8_payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        share8_target_md.write_text(
            _format_chat_markdown(
                title=str(share8_payload["title"]),
                source_url=str(share8_payload["share_url"]),
                conversation_id=None,
                status="retrieved_verbatim",
                body_text=main_text,
            ),
            encoding="utf-8",
        )
    if share8_target_json.exists():
        conversations[-1]["retrieval_status"] = "retrieved_verbatim"
        conversations[-1]["artifact_files"] = [share8_target_md.name, share8_target_json.name]

    ingested_conv_files: list[dict[str, Any]] = []
    if conversations_json and conversations_json.exists():
        parsed = parse_conversations_json(conversations_json, include_all=include_all_conversations)
        export_dir = output_dir / "imported_conversations"
        export_dir.mkdir(parents=True, exist_ok=True)
        for idx, item in enumerate(parsed, 1):
            slug = f"{idx:02d}_{_slugify(item['title'])}"
            json_out = export_dir / f"{slug}.json"
            md_out = export_dir / f"{slug}.md"
            json_out.write_text(json.dumps(item, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            md_out.write_text(
                _format_chat_markdown(
                    title=item["title"],
                    source_url=f"https://chatgpt.com/c/{item['conversation_id']}" if item["conversation_id"] else None,
                    conversation_id=item["conversation_id"] or None,
                    status="ingested_from_conversations_json",
                    messages=item["messages"],
                ),
                encoding="utf-8",
            )
            ingested_conv_files.append({"title": item["title"], "conversation_id": item["conversation_id"], "files": [md_out.name, json_out.name], "message_count": item["message_count"]})
            for conv in conversations:
                priv = conv.get("private_url") or ""
                if item["conversation_id"] and priv.endswith(item["conversation_id"]):
                    conv["retrieval_status"] = "ingested_from_conversations_json"
                    conv["artifact_files"] = [f"imported_conversations/{md_out.name}", f"imported_conversations/{json_out.name}"]

    ingested_html_files: list[dict[str, Any]] = []
    if html_dir and html_dir.exists():
        saved = ingest_saved_chat_files(html_dir)
        saved_dir = output_dir / "imported_saved_pages"
        saved_dir.mkdir(parents=True, exist_ok=True)
        for item in saved:
            txt_out = saved_dir / f"{_slugify(Path(item['filename']).stem)}.txt"
            txt_out.write_text(item["text"] + "\n", encoding="utf-8")
            ingested_html_files.append({"filename": item["filename"], "output_file": f"imported_saved_pages/{txt_out.name}", "sha256": item["sha256"], "char_count": item["char_count"]})

    scrape_evidence = None
    if share_index_json and share_index_json.exists():
        scrape_evidence = json.loads(share_index_json.read_text(encoding="utf-8"))

    index_payload: dict[str, Any] = {
        "schema_version": "medusa.history_index.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "conversations": conversations,
        "supplied_share_urls": SUPPLIED_SHARE_URLS,
        "scrape_probe_evidence": scrape_evidence,
        "workspace_continuation": WORKSPACE_CONTINUATION_MILESTONES,
        "imported_conversations": ingested_conv_files,
        "imported_saved_pages": ingested_html_files,
        "summary": {
            "cataloged_conversations": len(conversations),
            "retrieved_verbatim_count": sum(1 for c in conversations if c["retrieval_status"] == "retrieved_verbatim"),
            "ingested_from_conversations_json_count": len(ingested_conv_files),
            "ingested_from_html_dir_count": len(ingested_html_files),
            "blocked_or_unprobed_share_links": sum(1 for s in SUPPLIED_SHARE_URLS if s["status"] != "retrieved_verbatim"),
        },
    }

    (output_dir / "project_history_index.json").write_text(
        json.dumps(index_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output_dir / "PROJECT_EVOLUTION_INDEX.md").write_text(
        _render_index_markdown(index_payload),
        encoding="utf-8",
    )
    return index_payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Consolidate MEDUSA ChatGPT project history and Antigravity milestones.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--share8-json", type=Path, default=None)
    parser.add_argument("--share-index-json", type=Path, default=None)
    parser.add_argument("--conversations-json", type=Path, default=None)
    parser.add_argument("--html-dir", type=Path, default=None)
    parser.add_argument("--include-all-conversations", action="store_true")
    args = parser.parse_args(argv)

    result = consolidate_history(
        output_dir=args.output_dir,
        share8_json=args.share8_json,
        share_index_json=args.share_index_json,
        conversations_json=args.conversations_json,
        html_dir=args.html_dir,
        include_all_conversations=args.include_all_conversations,
    )
    print(json.dumps(result["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

