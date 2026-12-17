"""
Jira Cloud's REST API v3 returns issue descriptions (and comments) as
Atlassian Document Format (ADF) JSON, not plain text or markdown. This is a
small, deliberately simple walker that flattens ADF into readable plain text
good enough to hand to Claude as context. It does not try to be a complete
ADF renderer (no panels, no emoji, no mentions resolution) -- extend the
NODE_HANDLERS table below if a story type you care about needs more.
"""
from __future__ import annotations


def adf_to_text(node) -> str:
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if not isinstance(node, dict):
        return ""

    node_type = node.get("type")
    handler = NODE_HANDLERS.get(node_type, _default_handler)
    return handler(node)


def _children_text(node, sep: str = "") -> str:
    return sep.join(adf_to_text(child) for child in node.get("content", []) or [])


def _default_handler(node) -> str:
    # Unknown node types: just recurse into children so we don't silently
    # drop content, even if the formatting is imperfect.
    return _children_text(node)


def _text_handler(node) -> str:
    return node.get("text", "")


def _paragraph_handler(node) -> str:
    return _children_text(node) + "\n"


def _heading_handler(node) -> str:
    level = node.get("attrs", {}).get("level", 1)
    prefix = "#" * min(level, 6)
    return f"{prefix} {_children_text(node)}\n"


def _hard_break_handler(_node) -> str:
    return "\n"


def _bullet_list_handler(node) -> str:
    lines = []
    for item in node.get("content", []) or []:
        text = _children_text(item).strip()
        lines.append(f"- {text}")
    return "\n".join(lines) + "\n"


def _ordered_list_handler(node) -> str:
    lines = []
    for i, item in enumerate(node.get("content", []) or [], start=1):
        text = _children_text(item).strip()
        lines.append(f"{i}. {text}")
    return "\n".join(lines) + "\n"


def _list_item_handler(node) -> str:
    return _children_text(node)


def _code_block_handler(node) -> str:
    code = _children_text(node)
    return f"```\n{code}\n```\n"


def _table_handler(node) -> str:
    rows = []
    for row in node.get("content", []) or []:
        cells = [
            _children_text(cell).strip().replace("\n", " ")
            for cell in row.get("content", []) or []
        ]
        rows.append(" | ".join(cells))
    return "\n".join(rows) + "\n"


def _media_handler(_node) -> str:
    # Image/attachment reference -- we can't resolve the binary here, just
    # leave a marker so Claude (and whoever reviews the generated guide)
    # knows an attachment was present in the original story.
    return "[attached image/file omitted]"


NODE_HANDLERS = {
    "text": _text_handler,
    "paragraph": _paragraph_handler,
    "heading": _heading_handler,
    "hardBreak": _hard_break_handler,
    "bulletList": _bullet_list_handler,
    "orderedList": _ordered_list_handler,
    "listItem": _list_item_handler,
    "codeBlock": _code_block_handler,
    "table": _table_handler,
    "mediaSingle": _media_handler,
    "media": _media_handler,
}
