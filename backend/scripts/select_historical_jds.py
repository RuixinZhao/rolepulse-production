#!/usr/bin/env python
"""Select a small, auditable historical JD sample from the Stata replication data.

This stage is intentionally database-free so it can run with the local pandas
environment. It caps each published standard role at a small number of records
and favours year/company diversity before confidence.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from typing import Any

import pandas as pd


SENIORITY_WORDS = re.compile(r"(资深|高级|中高级|中级|初级|助理|专家|主任|实习生?|校招)")


def normalize_title(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    text = SENIORITY_WORDS.sub("", text)
    return "".join(character for character in text if character.isalnum())


def clean_text(value: Any) -> str:
    if pd.isna(value):
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def load_aliases(path: Path) -> tuple[dict[str, dict[str, str]], list[tuple[str, dict[str, str]]]]:
    by_alias: dict[str, list[dict[str, str]]] = defaultdict(list)
    with path.open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            alias = normalize_title(row["alias"])
            if alias:
                by_alias[alias].append({"role_id": row["role_id"], "role_name": row["name"], "alias": row["alias"]})
    unique = {alias: rows[0] for alias, rows in by_alias.items() if len({row["role_id"] for row in rows}) == 1}
    contains = sorted(
        ((alias, role) for alias, role in unique.items() if len(alias) >= 4),
        key=lambda item: len(item[0]),
        reverse=True,
    )
    return unique, contains


def match_role(title: str, exact: dict[str, dict[str, str]], contains: list[tuple[str, dict[str, str]]]) -> tuple[dict[str, str] | None, str]:
    key = normalize_title(title)
    if not key:
        return None, ""
    if key in exact:
        return exact[key], "alias_exact"
    candidates = [(alias, role) for alias, role in contains if alias in key]
    if not candidates:
        return None, ""
    role_ids = {role["role_id"] for _, role in candidates}
    if len(role_ids) != 1:
        return None, ""
    return candidates[0][1], "alias_contains"


def candidate_score(item: dict[str, Any]) -> tuple[float, int]:
    return (float(item["confidence"]), len(item["job_description"]))


def select_diverse(items: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    selected: list[dict[str, Any]] = []
    used: set[str] = set()
    companies: Counter[str] = Counter()
    by_year: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        by_year[int(item["year"])].append(item)
    for year in sorted(by_year):
        best = max(by_year[year], key=candidate_score)
        selected.append(best)
        used.add(best["fingerprint"])
        companies[best["company_name"]] += 1
        if len(selected) >= limit:
            return selected
    remaining = sorted(
        (item for item in items if item["fingerprint"] not in used),
        key=lambda item: (companies[item["company_name"]], -candidate_score(item)[0], -candidate_score(item)[1]),
    )
    for item in remaining:
        if len(selected) >= limit:
            break
        selected.append(item)
        companies[item["company_name"]] += 1
    return selected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--aliases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--per-role", type=int, default=10)
    args = parser.parse_args()

    exact, contains = load_aliases(args.aliases)
    candidates: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    scanned = confidence_passed = matched = 0
    columns = ["firm", "jobtitle", "citys", "minwage", "maxwage", "jobdesc", "exp", "headcount", "year", "conf_jobtitle", "conf_jobdesc"]
    for path in sorted(args.raw_dir.glob("raw_sample_part*.dta")):
        reader = pd.read_stata(path, columns=columns, convert_categoricals=False, chunksize=20_000)
        for frame in reader:
            scanned += len(frame)
            frame = frame[(frame["conf_jobtitle"] > 0.80) & (frame["conf_jobdesc"] > 0.80)]
            confidence_passed += len(frame)
            for row in frame.itertuples(index=False):
                title = clean_text(row.jobtitle)
                description = clean_text(row.jobdesc)
                company = clean_text(row.firm)
                if not title or len(description) < 40:
                    continue
                role, method = match_role(title, exact, contains)
                if role is None:
                    continue
                year = int(float(row.year))
                fingerprint = hashlib.sha256(f"{company}|{title}|{description}|{year}".encode()).hexdigest()
                confidence = min(float(row.conf_jobtitle), float(row.conf_jobdesc))
                item = {
                    "fingerprint": fingerprint,
                    "role_id": role["role_id"],
                    "role_name": role["role_name"],
                    "matched_alias": role["alias"],
                    "match_method": method,
                    "confidence": round(confidence, 6),
                    "company_name": company,
                    "job_title": title,
                    "city": clean_text(row.citys),
                    "salary_min": None if pd.isna(row.minwage) else float(row.minwage),
                    "salary_max": None if pd.isna(row.maxwage) else float(row.maxwage),
                    "experience": clean_text(row.exp),
                    "headcount": clean_text(row.headcount),
                    "year": year,
                    "job_description": description,
                    "source_file": path.name,
                }
                previous = candidates[role["role_id"]].get(fingerprint)
                if previous is None or candidate_score(item) > candidate_score(previous):
                    candidates[role["role_id"]][fingerprint] = item
                    matched += 1

    selected = []
    for role_id in sorted(candidates):
        selected.extend(select_diverse(list(candidates[role_id].values()), args.per_role))
    selected.sort(key=lambda item: (item["role_name"], item["year"], item["company_name"]))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for item in selected:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")
    report = {
        "scanned": scanned,
        "confidence_passed": confidence_passed,
        "matched_unique_candidates": sum(len(items) for items in candidates.values()),
        "selected_records": len(selected),
        "matched_roles": len({item["role_id"] for item in selected}),
        "per_role_limit": args.per_role,
        "year_counts": dict(sorted(Counter(str(item["year"]) for item in selected).items())),
        "role_counts": dict(sorted(Counter(item["role_name"] for item in selected).items())),
    }
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
