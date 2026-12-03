"""Run TLC sensitivity checks against six deliberate faults in temporary copies.

AI-assisted by Codex; human approval pending. This checks the bounded analysis
model, not application code. No project model is modified by this command.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def replace_in_action(source, action, old, new):
    start = source.index(action + " ==\n")
    end = source.find("\n\n", start)
    block = source[start:end]
    if block.count(old) != 1:
        raise ValueError(f"Expected one mutation site in {action}: {old}")
    return source[:start] + block.replace(old, new) + source[end:]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tlc-jar", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True, help="New or empty scratch directory")
    args = parser.parse_args()
    jar = args.tlc_jar.resolve(strict=True)
    scratch = args.out.resolve()
    if scratch.exists() and any(scratch.iterdir()):
        parser.error("--out must be new or empty")
    scratch.mkdir(parents=True, exist_ok=True)
    source = (ROOT / "KnowledgeEntry.tla").read_text(encoding="utf-8")
    cases = [
        ("draft_is_searchable", "OnlyApprovedIndexed", "DiscoverChangedContent",
         '/\\ UNCHANGED <<current, approved, indexed, answerTime, reviewCount>>',
         '/\\ indexed\' = {current + 1}\n    /\\ UNCHANGED <<current, approved, answerTime, reviewCount>>'),
        ("old_place_is_stated", "PendingChangeHasNoLocation", "DiscoverChangedContent",
         "/\\ answerPlace' = 0", "/\\ answerPlace' = current"),
        ("old_and_new_searchable", "OnlyCurrentIndexed", "PublishReviewedVersion",
         "/\\ indexed' = {pending}", "/\\ indexed' = approved \\cup {pending}"),
        ("expired_still_searchable", "RemovedContentIsNotDefaultEvidence", "Expire",
         "/\\ indexed' = {}", "/\\ indexed' = indexed"),
        ("duplicate_creates_version", "AllVersionsAndSnapshotsRetained", "ObserveSameContent",
         "/\\ UNCHANGED vars",
         "/\\ versions' = versions \\cup {MaxVersions}\n"
         "    /\\ UNCHANGED <<phase, current, pending, approved, snapshots, indexed, answerPlace, answerTime, notice, reviewCount>>"),
        ("withdraw_loses_snapshot", "AllVersionsAndSnapshotsRetained", "Withdraw",
         "/\\ UNCHANGED <<current, pending, versions, approved, snapshots, reviewCount>>",
         "/\\ snapshots' = {}\n    /\\ UNCHANGED <<current, pending, versions, approved, reviewCount>>"),
    ]
    results = []
    for name, rule, action, old, new in cases:
        case_dir = scratch / name
        case_dir.mkdir()
        mutated = replace_in_action(source, action, old, new)
        (case_dir / "KnowledgeEntry.tla").write_text(mutated, encoding="utf-8")
        (case_dir / "KnowledgeEntry.cfg").write_text(
            f"CONSTANT MaxVersions = 3\nINIT Init\nNEXT Next\nINVARIANT {rule}\n", encoding="utf-8"
        )
        result = subprocess.run(
            ["java", "-XX:+UseParallelGC", "-cp", str(jar), "tlc2.TLC", "-workers", "1", "-fp", "0",
             "-config", "KnowledgeEntry.cfg", "KnowledgeEntry.tla"],
            cwd=case_dir, capture_output=True, encoding="utf-8", errors="replace", timeout=45,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        log = result.stdout + result.stderr
        (case_dir / "tlc.out").write_text(log, encoding="utf-8")
        caught = result.returncode == 12 and f"Invariant {rule} is violated" in log
        depth = len(re.findall(r"^State \d+:", log, re.M))
        results.append(dict(case=name, action=action, expected_rule=rule, caught=caught,
                            exit_code=result.returncode, counterexample_states=depth))
        print(f'{"PASS" if caught else "FAIL"}: {name} -> {rule} ({depth} trace states)')
    summary = {
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "tlc_jar_sha256": hashlib.sha256(jar.read_bytes()).hexdigest(),
        "max_versions": 3,
        "purpose": "Detect deliberately introduced model faults; these are not defects in the final model.",
        "results": results,
    }
    (scratch / "sensitivity.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not all(r["caught"] for r in results):
        raise SystemExit("A fault was not caught as expected; inspect the scratch logs")


if __name__ == "__main__":
    main()
