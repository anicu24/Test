#!/usr/bin/env python3
"""
Reads one Jira story, asks Claude to turn it into a QA guide section (plain
text + an optional Mermaid flow diagram), renders the diagram to a PNG, and
publishes/updates that section on a single living Confluence page -- the
"Impalas QA Functional Guide".

Triggered by a GitHub Actions repository_dispatch event carrying an
ISSUE_KEY; see ../.github/workflows/update-qa-guide.yml and ../README.md.

The guide is not one page: it's a folder of pages, one per functionality
area (Bridge Validations, etc). Each run asks Claude which existing page
this story belongs to, or whether it needs a brand new one -- see
scripts/page_map.json, which this script reads and, when a new page gets
created, updates and commits back to the repo so future runs know about it.

Required environment variables -- see README.md "Secrets" section for where
each one comes from and how to scope it minimally:
  JIRA_BASE_URL            e.g. https://novartisdevelop.atlassian.net
  JIRA_EMAIL
  JIRA_API_TOKEN
  CONFLUENCE_BASE_URL      often the same site as Jira, e.g. https://novartisdevelop.atlassian.net/wiki
  CONFLUENCE_EMAIL
  CONFLUENCE_API_TOKEN
  CONFLUENCE_SPACE_KEY     e.g. LEAP
  CONFLUENCE_PARENT_ID     the folder new pages get created under (numeric id from its URL)
  ANTHROPIC_API_KEY
  ANTHROPIC_MODEL          optional, defaults to claude-sonnet-5
  ISSUE_KEY                e.g. LEAP-222840
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import requests

from adf_to_text import adf_to_text

PROMPT_TEMPLATE_PATH = Path(__file__).parent / "prompt_template.md"
PAGE_MAP_PATH = Path(__file__).parent / "page_map.json"
ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"

SECTION_START = "<!-- QA-GUIDE-SECTION:{key} -->"
SECTION_END = "<!-- /QA-GUIDE-SECTION:{key} -->"


def env(name: str, required: bool = True, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if required and not value:
        print(f"Missing required environment variable: {name}", file=sys.stderr)
        sys.exit(1)
    return value or ""


# --------------------------------------------------------------------------
# Jira
# --------------------------------------------------------------------------

def fetch_jira_issue(base_url: str, email: str, token: str, issue_key: str) -> dict:
    url = f"{base_url}/rest/api/3/issue/{issue_key}"
    resp = requests.get(
        url,
        auth=(email, token),
        params={"fields": "summary,description,issuetype,status,components"},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    fields = data["fields"]
    return {
        "key": data["key"],
        "summary": fields.get("summary", ""),
        "description_text": adf_to_text(fields.get("description")).strip(),
        "issue_type": (fields.get("issuetype") or {}).get("name", "Story"),
        "status": (fields.get("status") or {}).get("name", ""),
        "components": ", ".join(
            c.get("name", "") for c in (fields.get("components") or [])
        ) or "(none)",
    }


# --------------------------------------------------------------------------
# Page map -- which Confluence page each functionality area lives on
# --------------------------------------------------------------------------

def load_page_map() -> dict:
    if not PAGE_MAP_PATH.exists():
        return {}
    return json.loads(PAGE_MAP_PATH.read_text(encoding="utf-8"))


def save_page_map(page_map: dict) -> None:
    PAGE_MAP_PATH.write_text(
        json.dumps(page_map, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def format_known_pages(page_map: dict) -> str:
    if not page_map:
        return "(none yet -- this will be the first page in the guide)"
    lines = []
    for name, entry in page_map.items():
        keywords = ", ".join(entry.get("keywords", []))
        lines.append(f"- {name} (keywords: {keywords})")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# Claude
# --------------------------------------------------------------------------

def load_prompts() -> tuple[str, str]:
    """Split prompt_template.md into (system_prompt, user_prompt_template)."""
    raw = PROMPT_TEMPLATE_PATH.read_text(encoding="utf-8")
    parts = raw.split("# User prompt (templated at runtime)")
    if len(parts) != 2:
        raise ValueError("prompt_template.md must contain the '# User prompt' marker")
    system_prompt = parts[0].split("# System prompt", 1)[1].strip()
    user_template = parts[1].strip()
    return system_prompt, user_template


def generate_section(issue: dict, page_map: dict, model: str, api_key: str) -> dict:
    system_prompt, user_template = load_prompts()
    user_prompt = user_template.format(
        issue_key=issue["key"],
        issue_type=issue["issue_type"],
        summary=issue["summary"],
        status=issue["status"],
        components=issue["components"],
        description_text=issue["description_text"] or "(no description provided)",
        known_pages=format_known_pages(page_map),
    )

    resp = requests.post(
        ANTHROPIC_API_URL,
        headers={
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": 4000,
            "system": system_prompt,
            "messages": [{"role": "user", "content": user_prompt}],
        },
        timeout=120,
    )
    resp.raise_for_status()
    content_blocks = resp.json()["content"]
    text = "".join(b.get("text", "") for b in content_blocks if b.get("type") == "text")

    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        print("Claude did not return valid JSON. Raw response:\n" + text, file=sys.stderr)
        raise exc


# --------------------------------------------------------------------------
# Mermaid rendering
# --------------------------------------------------------------------------

def render_mermaid_png(mermaid_source: str, out_path: Path) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".mmd", delete=False) as f:
        f.write(mermaid_source)
        mmd_path = f.name

    subprocess.run(
        [
            "mmdc",
            "-i", mmd_path,
            "-o", str(out_path),
            "-b", "white",
            "-w", "1600",
            "--puppeteerConfigFile", str(Path(__file__).parent / "puppeteer-config.json"),
        ],
        check=True,
    )


# --------------------------------------------------------------------------
# Confluence
# --------------------------------------------------------------------------

def create_confluence_page(
    base_url: str, email: str, token: str, space_key: str, parent_id: str, title: str
) -> str:
    """Creates a new, empty page under parent_id and returns its new page id."""
    resp = requests.post(
        f"{base_url}/rest/api/content",
        auth=(email, token),
        json={
            "type": "page",
            "title": title,
            "space": {"key": space_key},
            "ancestors": [{"id": parent_id}],
            "body": {"storage": {"value": "<p></p>", "representation": "storage"}},
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["id"]


def get_confluence_page(base_url: str, email: str, token: str, page_id: str) -> dict:
    resp = requests.get(
        f"{base_url}/rest/api/content/{page_id}",
        auth=(email, token),
        params={"expand": "body.storage,version"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def upload_attachment(base_url: str, email: str, token: str, page_id: str, file_path: Path) -> None:
    # Confluence requires this header for attachment uploads specifically.
    headers = {"X-Atlassian-Token": "no-check"}
    with open(file_path, "rb") as f:
        resp = requests.post(
            f"{base_url}/rest/api/content/{page_id}/child/attachment",
            auth=(email, token),
            headers=headers,
            files={"file": (file_path.name, f, "image/png")},
            params={"allowDuplicated": "true"},
            timeout=60,
        )
    resp.raise_for_status()


def build_section_html(issue_key: str, section: dict, diagram_filename: str | None) -> str:
    body = section["storage_format_body"]
    diagram_html = ""
    if diagram_filename:
        diagram_html = (
            f'<ac:image><ri:attachment ri:filename="{diagram_filename}" /></ac:image>'
        )
        # Insert the diagram right after the first heading, so it sits above
        # the explanatory text -- matching the hand-made example.
        body = re.sub(r"(</h[23]>)", r"\1" + diagram_html, body, count=1)

    open_questions = section.get("open_questions") or []
    if open_questions:
        items = "".join(f"<li>{q}</li>" for q in open_questions)
        body += (
            '<ac:structured-macro ac:name="note">'
            f"<ac:rich-text-body><p><strong>Open questions for QA:</strong></p><ul>{items}</ul></ac:rich-text-body>"
            "</ac:structured-macro>"
        )

    return (
        f"{SECTION_START.format(key=issue_key)}"
        f'<h2>{section["section_title"]} ({issue_key})</h2>'
        f"{body}"
        f"{SECTION_END.format(key=issue_key)}"
    )


def merge_into_page_body(existing_body: str, issue_key: str, new_section_html: str) -> str:
    start_marker = SECTION_START.format(key=issue_key)
    end_marker = SECTION_END.format(key=issue_key)
    pattern = re.compile(re.escape(start_marker) + r".*?" + re.escape(end_marker), re.DOTALL)

    if pattern.search(existing_body):
        return pattern.sub(new_section_html, existing_body)
    # New story: append at the end of the page.
    return existing_body + new_section_html


def update_confluence_page(
    base_url: str, email: str, token: str, page_id: str, title: str, new_body: str, version: int
) -> None:
    resp = requests.put(
        f"{base_url}/rest/api/content/{page_id}",
        auth=(email, token),
        json={
            "id": page_id,
            "type": "page",
            "title": title,
            "body": {"storage": {"value": new_body, "representation": "storage"}},
            "version": {"number": version + 1},
        },
        timeout=30,
    )
    resp.raise_for_status()


def commit_page_map_if_changed(issue_key: str) -> None:
    """Commits scripts/page_map.json if this run changed it. No-op otherwise.
    Requires the workflow to grant `permissions: contents: write` and to
    have checked out with a token that can push (see workflow file)."""
    diff = subprocess.run(
        ["git", "diff", "--quiet", "--", str(PAGE_MAP_PATH)]
    )
    if diff.returncode == 0:
        print("No change to page_map.json -- nothing to commit.")
        return

    subprocess.run(["git", "config", "user.name", "github-actions[bot]"], check=True)
    subprocess.run(
        ["git", "config", "user.email", "github-actions[bot]@users.noreply.github.com"],
        check=True,
    )
    subprocess.run(["git", "add", str(PAGE_MAP_PATH)], check=True)
    subprocess.run(
        ["git", "commit", "-m", f"Add new QA guide page mapping for {issue_key}"],
        check=True,
    )
    subprocess.run(["git", "push"], check=True)
    print("Committed and pushed updated page_map.json.")


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main() -> None:
    jira_base = env("JIRA_BASE_URL")
    jira_email = env("JIRA_EMAIL")
    jira_token = env("JIRA_API_TOKEN")

    conf_base = env("CONFLUENCE_BASE_URL")
    conf_email = env("CONFLUENCE_EMAIL")
    conf_token = env("CONFLUENCE_API_TOKEN")
    conf_space_key = env("CONFLUENCE_SPACE_KEY")
    conf_parent_id = env("CONFLUENCE_PARENT_ID")

    anthropic_key = env("ANTHROPIC_API_KEY")
    anthropic_model = env("ANTHROPIC_MODEL", required=False, default="claude-sonnet-5")

    issue_key = env("ISSUE_KEY")

    print(f"[1/6] Fetching {issue_key} from Jira...")
    issue = fetch_jira_issue(jira_base, jira_email, jira_token, issue_key)

    print("[2/6] Asking Claude to draft the QA guide section and pick a page...")
    page_map = load_page_map()
    section = generate_section(issue, page_map, anthropic_model, anthropic_key)

    page_name = section["page_match"]["name"]
    page_is_new = bool(section["page_match"].get("is_new")) or page_name not in page_map

    if page_is_new:
        print(f"[3/6] No existing page matched well -- creating '{page_name}'...")
        new_page_id = create_confluence_page(
            conf_base, conf_email, conf_token, conf_space_key, conf_parent_id, page_name
        )
        page_map[page_name] = {"page_id": new_page_id, "keywords": []}
        save_page_map(page_map)
        conf_page_id = new_page_id
    else:
        print(f"[3/6] Matched existing page: '{page_name}'.")
        conf_page_id = page_map[page_name]["page_id"]

    diagram_filename = None
    if section.get("mermaid_diagram"):
        print("[4/6] Rendering Mermaid diagram to PNG...")
        diagram_filename = f"{issue_key}-flow.png"
        out_path = Path(diagram_filename)
        render_mermaid_png(section["mermaid_diagram"], out_path)
        upload_attachment(conf_base, conf_email, conf_token, conf_page_id, out_path)
    else:
        print("[4/6] No diagram warranted for this story -- skipping.")

    print("[5/6] Merging section into the page and publishing...")
    page = get_confluence_page(conf_base, conf_email, conf_token, conf_page_id)
    existing_body = page["body"]["storage"]["value"]
    section_html = build_section_html(issue_key, section, diagram_filename)
    new_body = merge_into_page_body(existing_body, issue_key, section_html)
    update_confluence_page(
        conf_base, conf_email, conf_token, conf_page_id,
        title=page["title"], new_body=new_body, version=page["version"]["number"],
    )

    print("[6/6] Saving page map changes, if any...")
    commit_page_map_if_changed(issue_key)

    if section.get("open_questions"):
        print("NOTE: Claude flagged open questions for QA -- check the page note panel:")
        for q in section["open_questions"]:
            print(f"  - {q}")

    print(f"Done. {issue_key} section published to '{page_name}' (page {conf_page_id}).")


if __name__ == "__main__":
    main()
