"""Repository-wide Markdown link, OpenAPI 3.1, and deterministic SVG drift checker.

AI-assisted: authored by Antigravity (Gemini 4) for Week 16 Day-0 CI.
Human review: pending PR review and sign-off.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
CODE_BLOCK_RE = re.compile(r"```.*?```", re.S)

SVG_RENDERERS = [
    "models/类图/render_analysis.py",
    "models/架构图/render_architecture.py",
    "models/数据库设计/render_er.py",
    "models/部署图/render_deployment.py",
]

EXPECTED_RESULT_TYPES = [
    "complete",
    "partial_missing",
    "partial_pending_change",
    "pending_only",
    "refused",
]


def check_markdown_links() -> list[str]:
    md_files: list[Path] = []
    for top in ("README.md", "AGENTS.md"):
        candidate = ROOT / top
        if candidate.exists():
            md_files.append(candidate)
    for folder in ("docs", "deploy"):
        base = ROOT / folder
        if base.exists():
            md_files.extend(sorted(base.rglob("*.md")))

    errors: list[str] = []
    for md in md_files:
        text = CODE_BLOCK_RE.sub("", md.read_text(encoding="utf-8"))
        for raw_target in LINK_RE.findall(text):
            target = raw_target.strip().split()[0]
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            path_part = target.split("#", 1)[0]
            if not path_part:
                continue
            resolved = (md.parent / path_part).resolve()
            if not resolved.exists():
                rel = md.relative_to(ROOT)
                errors.append(f"Broken relative link in {rel}: {raw_target}")
    print(f"Markdown link check: scanned {len(md_files)} files, {len(errors)} broken.")
    return errors


def check_openapi() -> list[str]:
    errors: list[str] = []
    spec_path = ROOT / "docs/04-设计规约/openapi-v0.1.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if spec.get("openapi") != "3.1.0":
        errors.append(f"Expected openapi 3.1.0, got {spec.get('openapi')}")

    def resolve(ptr: str) -> object:
        node: object = spec
        for part in ptr.lstrip("#/").split("/"):
            key = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(node, dict) or key not in node:
                raise KeyError(ptr)
            node = node[key]
        return node

    def walk_refs(obj: object) -> None:
        if isinstance(obj, dict):
            ref = obj.get("$ref")
            if isinstance(ref, str):
                try:
                    resolve(ref)
                except KeyError:
                    errors.append(f"Unresolved OpenAPI $ref: {ref}")
            for val in obj.values():
                walk_refs(val)
        elif isinstance(obj, list):
            for item in obj:
                walk_refs(item)

    walk_refs(spec)

    op_ids: list[str] = []
    for path, methods in spec.get("paths", {}).items():
        if not isinstance(methods, dict):
            continue
        for method, op in methods.items():
            if method in ("get", "post", "put", "patch", "delete"):
                op_id = op.get("operationId")
                if not (op_id and op.get("summary") and op.get("tags") and op.get("responses")):
                    errors.append(f"Incomplete OpenAPI operation: {method.upper()} {path}")
                if isinstance(op_id, str):
                    op_ids.append(op_id)

    if len(op_ids) != len(set(op_ids)):
        errors.append("Duplicate OpenAPI operationId detected")

    enum_vals = (
        spec.get("components", {})
        .get("schemas", {})
        .get("TurnAnswerResponse", {})
        .get("properties", {})
        .get("result_type", {})
        .get("enum")
    )
    if enum_vals != EXPECTED_RESULT_TYPES:
        errors.append(f"Unexpected TurnAnswerResponse.result_type enum: {enum_vals}")

    print(
        f"OpenAPI 3.1 check: {len(spec.get('paths', {}))} paths, "
        f"{len(op_ids)} operations, {len(errors)} errors."
    )
    return errors


def check_deterministic_svgs() -> list[str]:
    errors: list[str] = []
    for rel in SVG_RENDERERS:
        script = ROOT / rel
        if not script.exists():
            errors.append(f"Missing SVG renderer: {rel}")
            continue
        svgs = sorted(script.parent.glob("*.svg"))
        if len(svgs) != 1:
            errors.append(f"Expected 1 SVG next to {rel}, found {len(svgs)}")
            continue
        svg = svgs[0]
        before = hashlib.sha256(svg.read_bytes()).hexdigest()
        proc = subprocess.run(
            [sys.executable, str(script)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            errors.append(f"SVG renderer failed for {rel}: {proc.stderr.strip()}")
            continue
        after = hashlib.sha256(svg.read_bytes()).hexdigest()
        if before != after:
            errors.append(
                f"SVG drift detected for {svg.relative_to(ROOT)}: "
                f"run `python3 {rel}` and commit the regenerated SVG."
            )
    print(f"Deterministic SVG check: verified {len(SVG_RENDERERS)} renderers, {len(errors)} drifted.")
    return errors


def main() -> int:
    errors = [
        *check_markdown_links(),
        *check_openapi(),
        *check_deterministic_svgs(),
    ]
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print("All documentation, OpenAPI 3.1, and SVG determinism checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
