"""Read-only inventory for synthetic-resume source readiness (no raw PII output).

Run with backend/.venv/Scripts/python.exe. Optional pgdumplib can be supplied
via --dependency-dir; PostgreSQL is inspected offline, never restored.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import date
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.parse import urlparse
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.schemas.data_governance.knowledge_graph import validate_knowledge_graph


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def norm(value: object) -> str:
    return re.sub(r"\s+", "", str(value)).casefold()


def records(value: object) -> list[dict]:
    if isinstance(value, list):
        return [v for v in value if isinstance(v, dict)]
    if isinstance(value, dict):
        for key in ("records", "jobs", "items", "data", "normalized_jds"):
            if key in value and isinstance(value[key], list):
                return records(value[key])
        return [value]
    return []


def privacy_flags(text: str) -> dict[str, int]:
    # Candidate matches only, not confirmed personal data. Never persist matches.
    return {
        "mobile_candidate": len(re.findall(r"(?<!\d)1[3-9]\d{9}(?!\d)", text)),
        "email_candidate": len(re.findall(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", text)),
        "id_card_candidate": len(re.findall(r"(?<!\d)[1-9]\d{16}[\dXx](?!\d)", text)),
        "credential_assignment_candidate": len(re.findall(r"(?i)(?:api[_-]?key|access[_-]?token|password)\s*[=:]\s*[\"']?[^\s\"',}]{8,}", text)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--as-of", default="2026-11-11")
    parser.add_argument("--output-dir", default="docs/audits/resume_sources_2026-11-11")
    parser.add_argument("--dependency-dir")
    args = parser.parse_args()
    today = date.fromisoformat(args.as_of)
    out = (ROOT / args.output_dir).resolve()
    if not out.is_relative_to(ROOT):
        raise ValueError("Output must be within the repository")
    out.mkdir(parents=True, exist_ok=True)
    result = {"as_of": str(today), "scope": "local checkout and offline snapshots; no live DB or URL verification", "inputs": []}

    def track(path: Path) -> bytes:
        data = path.read_bytes()
        result["inputs"].append({"path": path.relative_to(ROOT).as_posix(), "bytes": len(data), "sha256": digest(data)})
        return data

    graphs = []
    issues = []
    skill_names, skill_ids, role_names = defaultdict(set), defaultdict(set), defaultdict(set)
    evidence_refs, evidence_texts = set(), set()
    totals = Counter()
    evidence_types, domains = Counter(), Counter()
    source_quality = Counter()
    pii = Counter()
    graph_rows = []
    for path in sorted((ROOT / "backend/data/knowledge-graphs").glob("*.json")):
        payload = json.loads(track(path))
        graphs.append(payload)
        _, report = validate_knowledge_graph(payload)
        totals["schema_valid_graphs"] += int(report.valid)
        for issue in report.issues:
            issues.append({"file": path.name, "severity": issue.severity, "code": issue.code, "path": issue.path})
        role = payload.get("role", {})
        role_names[norm(role.get("name", ""))].add(role.get("id"))
        row = {"file": path.name, "role_id": role.get("id"), "role_name": role.get("name"), "version": payload.get("version_meta", {}).get("content_version"), "schema_valid": report.valid, "errors": len(report.errors), "warnings": len(report.warnings)}
        row["implausible_experience"] = any(isinstance(role.get(k), (int, float)) and role[k] > 50 for k in ("experience_years_min", "experience_years_max"))
        totals["implausible_experience_graphs"] += row["implausible_experience"]
        for key in ("skills", "responsibilities", "requirements", "prerequisites", "responsibility_skills", "evidences"):
            totals[key] += len(payload.get(key, []))
        for skill in payload.get("skills", []):
            skill_names[norm(skill.get("name", ""))].add(skill.get("id"))
            skill_ids[skill.get("id")].add(norm(skill.get("name", "")))
        future = 0
        missing_source = 0
        for e in payload.get("evidences", []):
            evidence_types[e.get("source_type")] += 1
            source = str(e.get("source_ref") or "")
            evidence_refs.add(source)
            evidence_texts.add(norm(e.get("excerpt", "")))
            domains[urlparse(source).hostname or "non_url_reference"] += 1
            if "..." in source or source.strip().lower() in ("", "unknown", "n/a", "null"):
                source_quality["placeholder_or_truncated_refs"] += 1
            missing_source += not source.strip()
            if str(e.get("observed_at") or "") > str(today):
                future += 1
            pii.update(privacy_flags(str(e.get("excerpt", ""))))
        row.update(future_evidences=future, missing_source=missing_source)
        totals["future_evidences"] += future
        totals["graphs_with_future_evidences"] += bool(future)
        totals["future_created_graphs"] += str(payload.get("version_meta", {}).get("created_at", "")) > str(today)
        graph_rows.append(row)
    latest = {}
    for g in graphs:
        rid = g.get("role", {}).get("id")
        if rid not in latest or g["version_meta"]["content_version"] > latest[rid]["version_meta"]["content_version"]:
            latest[rid] = g
    result["graphs"] = {
        **totals, "files": len(graphs), "unique_role_ids": len(latest),
        "unique_normalized_role_names": len(role_names),
        "same_role_name_multiple_ids": sum(len(v) > 1 for v in role_names.values()),
        "unique_normalized_skill_names": len(skill_names), "unique_skill_ids": len(skill_ids),
        "same_skill_name_multiple_ids": sum(len(v) > 1 for v in skill_names.values()),
        "same_skill_id_multiple_names": sum(len(v) > 1 for v in skill_ids.values()),
        "unique_source_refs": len(evidence_refs), "unique_normalized_excerpts": len(evidence_texts),
        "statuses": dict(Counter(g["version_meta"]["status"] for g in graphs)),
        "issue_codes": dict(Counter((i["severity"] + ":" + i["code"]) for i in issues)),
        "evidence_types": dict(evidence_types), "top_domains": domains.most_common(20),
        "source_quality": dict(source_quality),
        "privacy_candidate_counts_in_excerpts": dict(pii),
        "latest_version_totals": {key: sum(len(g.get(key, [])) for g in latest.values()) for key in ("skills", "requirements", "responsibilities", "evidences")},
        "cross_role_name_examples": [{"name": k, "role_ids": sorted(v)} for k, v in role_names.items() if len(v) > 1][:12],
    }
    result["graphs"]["role_name_contains_replacement_or_question_mark"] = sum("\ufffd" in str(g["role"]["name"]) or "?" in str(g["role"]["name"]) for g in graphs)
    (out / "graph_issues.json").write_text(json.dumps(issues, ensure_ascii=False, indent=2), encoding="utf-8")
    with (out / "graph_inventory.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(graph_rows[0]))
        writer.writeheader()
        writer.writerows(graph_rows)

    result["seeds"] = {}
    for path in sorted((ROOT / "backend/data/seed").glob("*.json")):
        value = json.loads(track(path))
        result["seeds"][path.name] = {"top_type": type(value).__name__, "top_count": len(value), "source_types": dict(Counter(str(v.get("source_type")) for v in records(value)))}

    artifact_rows = []
    governed_records = []
    archive_graph_issues = Counter()
    archive_graphs = []
    # Full JSON/JSONL scan, no archive extraction; keeps raw text out of outputs.
    def scan_artifact(name: str, data: bytes, origin: str) -> None:
        text = data.decode("utf-8-sig", errors="replace")
        row = {"origin": origin, "path": name, "bytes": len(data), "sha256": digest(data), "parse_error": None}
        value = None
        try:
            if name.lower().endswith(".jsonl"):
                value = [json.loads(line) for line in text.splitlines() if line.strip()]
            elif name.lower().endswith(".json"):
                value = json.loads(text)
            if value is not None:
                recs = records(value)
                if name.endswith("/governed_jd_records.json"):
                    governed_records.extend(recs)
                if "/graph/" in name and isinstance(value, dict) and "schema_version" in value:
                    _, graph_report = validate_knowledge_graph(value)
                    archive_graphs.append({"path": name, "valid": graph_report.valid, "role_id": value.get("role", {}).get("id")})
                    archive_graph_issues.update(i.severity + ":" + i.code for i in graph_report.issues)
                row.update(records=len(recs), top_keys=sorted(value.keys()) if isinstance(value, dict) else [], record_keys=sorted({k for r in recs for k in r}), unique_exact_records=len({digest(json.dumps(r, sort_keys=True, ensure_ascii=False).encode()) for r in recs}))
                row["field_presence"] = {key: sum(bool(r.get(key)) for r in recs) for key in ("title", "job_title", "company", "description", "responsibilities", "requirements", "skills", "source_url", "url", "source_ref", "raw_text", "content", "text") if any(key in r for r in recs)}
                row["source_counts"] = dict(Counter(str(r.get("source") or r.get("source_type") or r.get("source_name") or "unspecified") for r in recs))
            row["privacy_candidates"] = privacy_flags(text)
        except (ValueError, TypeError) as exc:
            row["parse_error"] = type(exc).__name__
        artifact_rows.append(row)

    for path in sorted((ROOT / "Data").rglob("*")):
        if path.is_file():
            scan_artifact(path.relative_to(ROOT).as_posix(), track(path), "working_tree")
    archive_path = ROOT / "Storage/snapshot/Data.zip"
    track(archive_path)
    with zipfile.ZipFile(archive_path) as z:
        bad = z.testzip()
        result["archive"] = {"crc_failure": bad, "entries": len(z.infolist()), "files": sum(not i.is_dir() for i in z.infolist()), "uncompressed_bytes": sum(i.file_size for i in z.infolist())}
        for item in z.infolist():
            if not item.is_dir():
                scan_artifact(item.filename.replace("\\", "/"), z.read(item), "snapshot_zip")
    hashes = defaultdict(list)
    for row in artifact_rows:
        hashes[row["sha256"]].append(row["path"])
    result["archive"]["exact_duplicate_file_groups"] = [v for v in hashes.values() if len(v) > 1]
    result["artifacts"] = artifact_rows
    raw_hashes = Counter(digest(norm(r.get("raw_text", "")).encode()) for r in governed_records if r.get("raw_text"))
    result["governed_jds"] = {
        "record_occurrences": len(governed_records),
        "unique_record_ids": len({r.get("record_id") for r in governed_records}),
        "unique_source_urls": len({r.get("source_url") for r in governed_records}),
        "unique_normalized_raw_text_hashes": len(raw_hashes),
        "exact_text_duplicate_excess": sum(v - 1 for v in raw_hashes.values()),
        "field_present": {key: sum(bool(r.get(key)) for r in governed_records) for key in ("job_title", "company_name", "responsibilities", "requirements", "skills", "education", "experience", "raw_text", "source_url")},
        "future_published_records": sum(str(r.get("published_at") or "")[:10] > str(today) for r in governed_records),
        "experience_gt_50": sum(any(isinstance(r.get(k), (int, float)) and r[k] > 50 for k in ("experience_min_years", "experience_max_years")) for r in governed_records),
        "compliance_status": dict(Counter(str(r.get("compliance_status")) for r in governed_records)),
        "cleaning_status": dict(Counter(str(r.get("cleaning_status")) for r in governed_records)),
        "sources": dict(Counter(str(r.get("source_name")) for r in governed_records)),
        "privacy_in_raw_text": dict(sum((Counter(privacy_flags(str(r.get("raw_text") or ""))) for r in governed_records), Counter())),
        "privacy_in_business_fields_excluding_urls_and_ids": dict(sum((Counter(privacy_flags(json.dumps({k:r.get(k) for k in ("job_title", "responsibilities", "requirements", "skills", "raw_text")}, ensure_ascii=False))) for r in governed_records), Counter())),
    }
    result["governed_jds"]["strict_first_pass_candidates"] = sum(
        r.get("cleaning_status") == "valid" and bool(r.get("job_title")) and bool(r.get("responsibilities")) and bool(r.get("skills"))
        and str(r.get("published_at") or "")[:10] <= str(today)
        and not any(isinstance(r.get(k), (int, float)) and r[k] > 50 for k in ("experience_min_years", "experience_max_years"))
        and not any(privacy_flags(str(r.get("raw_text") or "")).values())
        for r in governed_records
    )
    result["archive_graphs"] = {"files": len(archive_graphs), "schema_valid": sum(g["valid"] for g in archive_graphs), "unique_role_ids": len({g["role_id"] for g in archive_graphs}), "issue_codes": dict(archive_graph_issues)}

    sqlite_path = ROOT / "backend/storage/demo.db"
    track(sqlite_path)
    con = sqlite3.connect(sqlite_path.as_uri() + "?mode=ro", uri=True)
    con.execute("PRAGMA query_only=ON")
    result["sqlite"] = {"integrity": con.execute("PRAGMA integrity_check").fetchone()[0], "tables": {}}
    for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
        quoted = '"' + name.replace('"', '""') + '"'
        columns = [r[1] for r in con.execute(f"PRAGMA table_info({quoted})")]
        info = {"count": con.execute(f"SELECT COUNT(*) FROM {quoted}").fetchone()[0], "columns": columns}
        # Only aggregate candidate pattern counts, never export account/resume values.
        if any(token in name for token in ("job", "skill", "role", "source", "evidence")):
            flags = Counter()
            for row in con.execute(f"SELECT * FROM {quoted}"):
                flags.update(privacy_flags(" ".join(str(v) for v in row if v is not None)))
            info["privacy_candidates"] = dict(flags)
        result["sqlite"]["tables"][name] = info
    sqlite_skill_names = {norm(row[0]) for row in con.execute("SELECT name FROM skill_catalog")}
    result["sqlite"]["skill_name_overlap"] = {
        "graph_names_in_sqlite_catalog": len(set(skill_names) & sqlite_skill_names),
        "graph_names_outside_sqlite_catalog": len(set(skill_names) - sqlite_skill_names),
    }
    result["sqlite"]["job_source_types"] = dict(con.execute("SELECT source_type,COUNT(*) FROM talent_jobs GROUP BY source_type"))
    con.close()

    dump_path = ROOT / "Storage/snapshot/database.dump"
    track(dump_path)
    result["postgres_snapshot"] = {}
    try:
        if args.dependency_dir:
            sys.path.insert(0, str((ROOT / args.dependency_dir).resolve()))
        import pgdumplib
        dump = pgdumplib.load(str(dump_path))
        result["postgres_snapshot"]["tables"] = []
        for entry in dump.entries:
            if entry.desc == "TABLE DATA":
                data_rows = list(dump.table_data(entry.namespace, entry.tag))
                count = len(data_rows)
                result["postgres_snapshot"]["tables"].append({"schema": entry.namespace, "table": entry.tag, "rows": count})
                if entry.namespace == "core" and entry.tag == "normalized_jds":
                    match = re.search(r"\((.*?)\)", entry.copy_stmt or "")
                    columns = [c.strip().strip('"') for c in match.group(1).split(",")] if match else []
                    pg_records = [dict(zip(columns, row)) for row in data_rows]
                    zip_ids = {r.get("record_id") for r in governed_records}
                    pg_ids = {r.get("record_id") for r in pg_records}
                    result["postgres_snapshot"]["jd_overlap_with_zip"] = {"shared_record_ids": len(zip_ids & pg_ids), "pg_only_record_ids": len(pg_ids - zip_ids), "zip_only_record_ids": len(zip_ids - pg_ids)}
        result["postgres_snapshot"]["status"] = "offline_parsed"
    except Exception as exc:
        result["postgres_snapshot"].update(status="unavailable", error_type=type(exc).__name__, reason=str(exc)[:250])

    result["existing_benchmark"] = {}
    benchmark_texts = {}
    benchmark_text_errors = []
    for sub in ("resumes", "robust/resumes"):
        paths = sorted((ROOT / "resume_extraction_accuracy" / sub).glob("*"))
        files = [p for p in paths if p.is_file()]
        result["existing_benchmark"][sub] = {"files": len(files), "extensions": dict(Counter(p.suffix for p in files)), "unique_file_hashes": len({digest(track(p)) for p in files})}
        for path in files:
            try:
                if path.suffix == ".pdf":
                    import fitz
                    with fitz.open(path) as doc:
                        text = "\n".join(page.get_text() for page in doc)
                elif path.suffix == ".docx":
                    from docx import Document
                    doc = Document(path)
                    text = "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
                else:
                    continue
                benchmark_texts[(sub, path.stem)] = text
            except Exception as exc:
                benchmark_text_errors.append({"file": path.name, "type": type(exc).__name__})
    for sub in ("gold/synthetic_gold.csv", "robust/gold.csv"):
        path = ROOT / "resume_extraction_accuracy" / sub
        rows = list(csv.DictReader(io.StringIO(track(path).decode("utf-8-sig"))))
        result["existing_benchmark"][sub] = {"facts": len(rows), "columns": list(rows[0]), "unique_resume_ids": len({r.get("简历编号", r.get("resume_id")) for r in rows})}
        texts_sub = "robust/resumes" if sub.startswith("robust/") else "resumes"
        ids = {r.get("简历编号", r.get("resume_id")) for r in rows}
        file_ids = {key[1] for key in benchmark_texts if key[0] == texts_sub}
        result["existing_benchmark"][sub]["gold_ids_missing_readable_file"] = sorted(ids - file_ids)
        result["existing_benchmark"][sub]["file_ids_missing_gold"] = sorted(file_ids - ids)
        # A substring check is a warning heuristic, not semantic gold verification.
        mismatches = Counter()
        for r in rows:
            rid = r.get("简历编号", r.get("resume_id"))
            text = benchmark_texts.get((texts_sub, rid), "")
            expected = r.get("人工标准答案", "")
            if expected and norm(expected) not in norm(text):
                mismatches[r.get("字段", "unknown")] += 1
        result["existing_benchmark"][sub]["gold_not_literal_substring_by_field"] = dict(mismatches)
    result["existing_benchmark"]["read_errors"] = benchmark_text_errors
    result["existing_benchmark"]["empty_native_text_files"] = sum(not t.strip() for t in benchmark_texts.values())
    base_ids = {rid for sub, rid in benchmark_texts if sub == "resumes"}
    robust_ids = {rid for sub, rid in benchmark_texts if sub == "robust/resumes"}
    result["existing_benchmark"]["cross_set_resume_id_overlap"] = len(base_ids & robust_ids)
    # Verify that the audit did not change any source bytes.
    result["verification"] = {"inputs_unchanged": all(digest((ROOT / item["path"]).read_bytes()) == item["sha256"] for item in result["inputs"])}
    snapshot_readme = (ROOT / "Storage/snapshot/README.txt").read_text(encoding="utf-8-sig")
    result["verification"]["snapshot_readme_hashes_match"] = all(
        item["sha256"].upper() in snapshot_readme.upper()
        for item in result["inputs"] if item["path"] in ("Storage/snapshot/Data.zip", "Storage/snapshot/database.dump")
    )
    result["inputs"].sort(key=lambda r: r["path"])
    (out / "audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(out), "graphs": result["graphs"], "archive": result["archive"], "sqlite_tables": {k: v["count"] for k,v in result["sqlite"]["tables"].items()}, "postgres_snapshot": result["postgres_snapshot"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
