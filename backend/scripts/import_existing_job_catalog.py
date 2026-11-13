"""Import the existing SQLite talent job catalog into PostgreSQL governance storage."""
from __future__ import annotations

import json
import sqlite3
import hashlib
from pathlib import Path

from sqlalchemy import create_engine, text


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    sqlite_path = root / "data" / "jobgraph.db"
    database_url = "postgresql://jobgraph:jobgraph_dev_password@localhost:5432/jobgraph_kg"
    sqlite = sqlite3.connect(sqlite_path)
    sqlite.row_factory = sqlite3.Row
    engine = create_engine(database_url)
    def postgres_skill_id(value: str) -> str:
        return value if value.startswith("skill_") else f"skill_{hashlib.sha256(value.encode()).hexdigest()[:24]}"
    with engine.begin() as conn:
        skills = sqlite.execute("select * from skill_catalog").fetchall()
        for s in skills:
            conn.execute(text("""insert into core.skills (skill_id,name,aliases,category,alignment_status,metadata)
                values (:id,:name,:aliases,'foundation','aligned',cast(:metadata as jsonb))
                on conflict (skill_id) do update set name=excluded.name, metadata=excluded.metadata"""),
                {"id": postgres_skill_id(s["id"]), "name": s["name"], "aliases": [], "metadata": json.dumps({"source_type": s["source_type"], "version": s["version"], "source_skill_id": s["id"]})})
        jobs = sqlite.execute("select * from talent_jobs where active=1").fetchall()
        versions = sqlite.execute("select * from talent_job_versions").fetchall()
        for j in jobs:
            conn.execute(text("""insert into core.roles (role_id,name,normalized_name,definition,status,industries,metadata)
                values (:id,:name,:normalized,:definition,'published',:industries,cast(:metadata as jsonb))
                on conflict (role_id) do update set name=excluded.name, definition=excluded.definition,
                industries=excluded.industries, metadata=excluded.metadata, status='published'"""),
                {"id": j["id"], "name": j["name"], "normalized": j["name"], "definition": j["description"] or j["name"],
                 "industries": [j["industry"]] if j["industry"] else [], "metadata": json.dumps({"source_type": j["source_type"], "imported_from": "sqlite"})})
            conn.execute(text("""insert into core.role_aliases (alias_id,role_id,alias,normalized_alias,source,status,taxonomy_version)
                values (:id,:role,:alias,:normalized,'historical','active','role-taxonomy-v1') on conflict do nothing"""),
                {"id": f"alias_{j['id']}", "role": j["id"], "alias": j["name"], "normalized": j["name"]})
        for v in versions:
            version_num = int(str(v["version"]).split(".")[0]) if str(v["version"]).split(".")[0].isdigit() else 1
            rv = f"{v['job_id']}_v{version_num}"
            conn.execute(text("""insert into core.role_versions (role_version_id,role_id,content_version,status,effective_from,change_summary)
                values (:rv,:role,:num,'published',cast(:date as date),'[]'::jsonb) on conflict do nothing"""),
                {"rv": rv, "role": v["job_id"], "num": version_num, "date": str(v["published_at"])[:10]})
            for req in json.loads(v["requirements"] or "[]"):
                source_skill_id = str(req.get("skill_id") or "")
                if not source_skill_id:
                    continue
                skill_id = postgres_skill_id(source_skill_id)
                conn.execute(text("""insert into core.role_skill_requirements
                    (requirement_id,role_version_id,role_id,skill_id,required_level,requirement_type,weight,audit_status,metadata)
                    values (:id,:rv,:role,:skill,:level,:type,:weight,'approved',cast(:meta as jsonb)) on conflict do nothing"""),
                    {"id": f"req_{v['job_id']}_{version_num}_{skill_id}", "rv": rv, "role": v["job_id"], "skill": skill_id,
                     "level": 3 if req.get("level_required") == "advanced" else 2, "type": req.get("requirement", "required"),
                     "weight": float(req.get("importance") or 0.5), "meta": json.dumps(req, ensure_ascii=False)})
        graph_files = list((root / "data" / "knowledge-graphs").glob("*.json"))
        imported_graphs = 0
        for path in graph_files:
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                role = payload.get("role") or {}
                graph_id = str(payload.get("graph_id") or "")
                role_id = str(role.get("id") or "")
                if not graph_id or not role_id or not graph_id.endswith(tuple(f"_v{i}" for i in range(1, 100))):
                    continue
                meta = payload.get("version_meta") or {}
                conn.execute(text("""insert into core.roles (role_id,name,normalized_name,definition,status,industries,metadata)
                    values (:id,:name,:normalized,:definition,:status,:industries,cast(:meta as jsonb))
                    on conflict (role_id) do update set name=excluded.name, definition=excluded.definition,
                    industries=excluded.industries, metadata=excluded.metadata"""),
                    {"id": role_id, "name": role.get("name") or role_id, "normalized": role.get("name") or role_id,
                     "definition": role.get("definition") or role.get("name") or role_id,
                     "status": "published" if meta.get("status") == "published" else "draft",
                     "industries": role.get("industries") or [], "meta": json.dumps({"imported_from": str(path.name), "graph_payload": True})})
                conn.execute(text("""insert into core.knowledge_graph_snapshots
                    (graph_id,schema_version,role_id,content_version,status,effective_from,version_meta,graph_payload,emerging_metrics)
                    values (:gid,'2.0',:rid,:cv,:status,cast(:effective as date),cast(:meta as jsonb),cast(:payload as jsonb),cast(:metrics as jsonb))
                    on conflict (graph_id) do nothing"""),
                    {"gid": graph_id, "rid": role_id, "cv": int(meta.get("content_version") or 1),
                     "status": "published" if meta.get("status") == "published" else "draft",
                     "effective": meta.get("effective_from"), "meta": json.dumps(meta, ensure_ascii=False),
                     "payload": json.dumps(payload, ensure_ascii=False), "metrics": json.dumps(payload.get("emerging_metrics") or {}, ensure_ascii=False)})
                imported_graphs += 1
            except Exception:
                continue
    print(f"imported skills={len(skills)} jobs={len(jobs)} versions={len(versions)} graphs={imported_graphs}")


if __name__ == "__main__":
    main()
