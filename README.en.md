<div align="center">

<img src="frontend/public/role-pulse-mark.png" width="88" alt="RolePulse logo" />

# RolePulse

### Evidence-driven job intelligence and talent decision platform

Job evolution · Traceable evidence · Talent matching · Career growth

RolePulse connects jobs, skills, people, and industry signals in a versioned knowledge graph. It helps teams understand how work is changing, inspect the evidence behind each conclusion, and turn skill gaps into actionable next steps.

[![Simplified Chinese](https://img.shields.io/badge/Language-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-1677ff?style=for-the-badge)](README.md)
[![English](https://img.shields.io/badge/Language-English-59636e?style=for-the-badge)](README.en.md)

[![Vue](https://img.shields.io/badge/Vue-3.5-42b883?logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.7-3178c6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169e1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Neo4j](https://img.shields.io/badge/Neo4j-5-008cc1?logo=neo4j&logoColor=white)](https://neo4j.com/)
[![Quality checks](https://github.com/RuixinZhao/jobgraph-kg/actions/workflows/quality.yml/badge.svg?branch=main)](https://github.com/RuixinZhao/jobgraph-kg/actions/workflows/quality.yml)

</div>

![RolePulse product landing page](docs/assets/rolepulse-home-current-2026-11-05.png)

<details>
<summary>Explore the knowledge graph panorama</summary>

![RolePulse knowledge graph panorama](docs/assets/rolepulse-panorama-2026-08-17.png)

</details>

## Overview

RolePulse (repository: jobgraph-kg) is a locally runnable prototype for job capability intelligence and talent decisions, focused on next-generation information technology roles. It brings multi-source job descriptions, role versions, skills, responsibilities, source evidence, talent profiles, and learning resources into one data and graph system.

The platform follows an evidence-first approach: rules and models can propose conclusions, while important decisions remain traceable to their source, date, text excerpt, confidence, and review status. It serves candidates, enterprise HR teams, and expert administrators across job intelligence, matching, career growth, and graph governance.

## Product workflow

```mermaid
flowchart TB
    A[Job and industry signals] --> B[Parsing, cleaning, deduplication, and evidence governance]
    B --> C[Emerging-role discovery and capability evolution]
    C --> D[Versioned job knowledge graph]
    D --> E[Resume profiles and explainable matching]
    E --> F[Career growth paths]
    F --> G[Expert review and graph publication]
    G --> C
```

## Features

| Area | What it provides |
|---|---|
| Job intelligence | Emerging-role discovery, role profiles, version comparisons, and capability evolution |
| Knowledge graph | Explore jobs, skills, relationships, prerequisites, and evidence |
| Evidence governance | Source traceability, quality checks, confidence, and human review |
| Talent profiles | Resume parsing for PDF / DOC / DOCX with profile review |
| Matching and growth | Explainable skill gaps, learning steps, and career paths |
| Enterprise and governance | Job requests, candidate diagnosis, graph drafts, review, and publication |

## Shared database (2026-11-13)

The **59,162 JobResearchHub `ee359ec` JDs are merged into the existing project database snapshots**, tracked on `main` with Git LFS. The shared database contains **60,001 JDs** (839 existing + 59,162 new), 313 role entries and 6,358 role assignments. This addition includes 134 batches and 940 archive files.

Install Git LFS, run `git lfs install` and `git lfs pull`, then use the existing Docker startup commands. Both the standard stack and quickstart restore the merged database into a new volume and populate the backend's Data mount automatically. Existing volumes are retained; use the [incremental update instructions](datasets/job-research-hub-ee359ec/README.md) for an existing database. The maintainer's working database has 60,010 JDs because its pre-import baseline was 848.

## Graph data snapshot

Snapshot synchronized on 2026-11-04. Counts use different scopes: generated graph documents are not equivalent to the visible panorama projection.

| Metric | Count | Scope |
|---|---:|---|
| Generated role graph drafts | 117 | Eligible standard roles in the PostgreSQL batch |
| Panorama nodes | 2,498 | 330 job nodes and 2,168 skill nodes |
| Panorama relationships | 4,496 | 3,720 job-skill requirements and 776 skill prerequisites |
| Local immutable JSON versions | 413 | Historical versions included |

These research/demo figures are not a live or complete view of the labor market. All 117 drafts were saved; 110 were mirrored to Neo4j, while seven were affected by gaps in pre-existing version history. The panorama uses a SQLite projection and remains available. See the [generation audit](docs/DEEPSEEK_GRAPH_RUN_2026-11-04.md).

## Roles

| Role | Capabilities |
|---|---|
| Candidate (ROLE_USER) | Resume profile, job matching, skill-gap analysis, and career paths |
| Enterprise HR (ROLE_HR) | Enterprise workspace, job requests, and talent diagnosis |
| Expert administrator (ROLE_ADMIN) | Application review, graph governance, version publication, and system administration |

Individuals can register. HR and administrator accounts are configured on the server. Authorization is determined by the backend and cannot be elevated through frontend request parameters.

## Full-stack setup

The full deployment runs PostgreSQL, Alembic migrations, FastAPI, Vue/Nginx, and Neo4j. It connects to the configured working database. Set strong, unique passwords and secrets in .env; never commit credentials or resume data.

```bash
git lfs install
git clone https://github.com/RuixinZhao/jobgraph-kg.git
cd jobgraph-kg
git lfs pull
cp .env.example .env
# Set strong PostgreSQL, Neo4j, auth, and organization account secrets in .env.
docker compose --env-file .env --profile neo4j up -d --build
```

Open http://127.0.0.1:5173 for the product, http://127.0.0.1:5172/docs for the API docs, and http://127.0.0.1:7474 for Neo4j Browser. Check service status with:

```bash
docker compose --env-file .env --profile neo4j ps
```

Avoid docker compose down -v unless you intend to delete the database volumes.

## Quick demo

The isolated quick demo uses separate ports and volumes and initializes from a demo snapshot. It does not connect to the full system's default data volumes.

```bash
sh quickstart/scripts/start_quickstart.sh
```

Open the demo at http://localhost:55173. API health is available at http://localhost:55172/api/v1/health, and Neo4j Browser at http://localhost:57474. Demo accounts and reset instructions are in [quickstart/README.md](quickstart/README.md). Change demo credentials before any public deployment.

## Local development

Start the backend and frontend in separate terminals.

Backend:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --host 127.0.0.1 --port 5172 --reload
```

Frontend:

```bash
cd frontend
corepack enable
pnpm install --frozen-lockfile
pnpm dev
```

The frontend is available at http://localhost:5173 and uses VITE_API_BASE_URL for the backend. For a mock-only demo, run VITE_USE_MOCK=true pnpm dev.

## Architecture

```mermaid
flowchart TB
    UI[Vue 3 · TypeScript · Element Plus]
    API[FastAPI · Pydantic]
    AUTH[Argon2id · HttpOnly session cookies]
    PG[(PostgreSQL 16)]
    GRAPH[Versioned JSON graph store]
    NEO[(Neo4j 5)]
    INDEX[(SQLite graph query index)]
    DOC[PDF / DOCX parsing · optional OCR]
    LLM[Optional iFlytek Spark integration]

    UI -->|REST · same-origin proxy| API
    API --> AUTH
    API --> PG
    API --> GRAPH
    API --> NEO
    API --> INDEX
    API --> DOC
    API -.optional.-> LLM
```

| Layer | Technology |
|---|---|
| Web | Vue 3, TypeScript, Vite, Vue Router, Pinia |
| UI and charts | Element Plus, ECharts, AntV G6 |
| API | FastAPI, Pydantic, SQLAlchemy, Alembic |
| Storage | PostgreSQL 16, Neo4j 5, versioned JSON graph files, SQLite query index |
| Documents | PDF / DOC / DOCX parsing and optional OCR |
| Tests | Pytest, Vitest, Vue Test Utils, Playwright |

## Main pages

| Route | Page | Access |
|---|---|---|
| /login | Public landing, graph preview, and sign-in | Public |
| /dashboard | Dashboard | HR, Admin |
| /emerging-roles | Emerging roles | HR, Admin |
| /evolution | Capability evolution | HR, Admin |
| /graph | Job knowledge graph | Signed-in users |
| /resumes | Resumes and talent profiles | Candidate, HR |
| /matching | Job matching | Candidate, HR |
| /career-path | Career paths | Candidate, HR |
| /enterprise | Enterprise workspace | HR |
| /graph-governance | Graph governance | Admin |

## Quality checks

Run the frontend checks and backend tests before opening a pull request:

```bash
cd frontend
pnpm lint
pnpm typecheck
pnpm test:unit
pnpm build
cd ../backend
python -m pytest -q
```

GitHub Actions runs the repository quality workflow for pull requests targeting main. See [Quality checks](.github/workflows/quality.yml) for the current workflow.

## Documentation

| Document | Description |
|---|---|
| [QUICKSTART_DOCKER.md](QUICKSTART_DOCKER.md) | Isolated Docker demo |
| [quickstart/README.md](quickstart/README.md) | Demo accounts, snapshot, and reset |
| [docs/API_CONTRACT.md](docs/API_CONTRACT.md) | API requests and responses |
| [docs/KNOWLEDGE_GRAPH_SCHEMA.md](docs/KNOWLEDGE_GRAPH_SCHEMA.md) | Knowledge graph v2.0 schema |
| [docs/USER_GUIDE.md](docs/USER_GUIDE.md) | User guide |
| [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md) | Product scope and implementation boundaries |
| [docs/PG_GRAPH_INTEGRATION_2026-11-04.md](docs/PG_GRAPH_INTEGRATION_2026-11-04.md) | PostgreSQL graph integration notes |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Collaboration and pull request guidelines |

## Scope, security, and data use

RolePulse is a research and product prototype for local deployment, demonstrations, and continued development. Some workflows may use seed data, rule-based fallbacks, in-memory task state, or placeholder endpoints. Consult [docs/PROJECT_OVERVIEW.md](docs/PROJECT_OVERVIEW.md) for implementation boundaries. Do not treat this prototype as a production recruitment SaaS or make automated high-impact decisions from its outputs.

Demo and synthetic data do not represent the complete labor market. Matching results support decisions and require human review against available evidence. Never commit .env files, API credentials, real resumes, database dumps, or restricted datasets. Use strong, unique deployment secrets and enable AUTH_COOKIE_SECURE=true behind HTTPS. Resume originals are managed by the backend's retention policy and must not be stored in frontend storage.

<div align="center">

RolePulse · Make every change in work visible through evidence.

</div>
