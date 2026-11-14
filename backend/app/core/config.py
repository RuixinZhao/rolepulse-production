import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


BACKEND_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(BACKEND_ROOT / ".env", override=False)

# The application's transactional data lives in PostgreSQL.  This fallback is
# intentionally incomplete (no password) so a missing local configuration
# fails visibly instead of silently creating a second SQLite business database.
DEFAULT_PRIMARY_DATABASE_URL = "postgresql+psycopg2://jobgraph@localhost:5432/jobgraph_kg"


def _csv_env(name: str, default: str) -> list[str]:
    value = os.getenv(name, default)
    return [item.strip() for item in value.split(",") if item.strip()]


def _primary_database_auto_create_schema() -> bool:
    """Require Alembic for PostgreSQL; keep explicitly configured test SQLite usable."""
    configured = os.getenv("BACKEND_AUTO_CREATE_SCHEMA")
    if configured is not None:
        return configured.strip().lower() in {"1", "true", "yes", "on"}
    return os.getenv("BACKEND_DATABASE_URL", "").strip().startswith("sqlite")


def _unified_governance_database_url() -> str:
    """Use the migrated primary PostgreSQL database for all governance reads.

    The operational matching tables and the ``core`` governance schema are
    migrated together.  A stale local ``GOVERNANCE_STORAGE_DATABASE_URL`` must
    therefore not split a PostgreSQL runtime onto a second, incompatible
    database connection.
    """
    primary = os.getenv("BACKEND_DATABASE_URL", "").strip()
    if primary.startswith(("postgresql", "postgres")):
        return primary
    return os.getenv(
        "GOVERNANCE_STORAGE_DATABASE_URL", os.getenv("DATABASE_URL", "")
    ).strip()


def _spark_credentials() -> tuple[str, str, str]:
    api_password = os.getenv("SPARK_API_PASSWORD", "").strip()
    api_key = os.getenv("SPARK_API_KEY", "").strip()
    api_secret = os.getenv("SPARK_API_SECRET", "").strip()

    # MaaS HTTP uses APIKey:APISecret as one APIPassword. Accept the same
    # combined value in SPARK_API_KEY so either console copy format works.
    combined = api_password or (api_key if ":" in api_key else "")
    if combined and ":" in combined:
        combined_key, combined_secret = combined.split(":", 1)
        api_key = api_key if api_key and ":" not in api_key else combined_key
        api_secret = api_secret or combined_secret
        api_password = combined

    return api_password, api_key, api_secret


SPARK_API_PASSWORD, SPARK_API_KEY, SPARK_API_SECRET = _spark_credentials()
USE_SPARK_FOR_RESUMES = os.getenv("BACKEND_LLM_PROVIDER", "").strip().lower() == "spark"


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("BACKEND_APP_NAME", "jobgraph-kg API")
    app_version: str = os.getenv("BACKEND_APP_VERSION", "0.1.0")
    api_prefix: str = os.getenv("BACKEND_API_PREFIX", "/api/v1")
    neo4j_uri: str = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user: str = os.getenv("NEO4J_USER", "neo4j")
    neo4j_password: str = os.getenv("NEO4J_PASSWORD", "")
    neo4j_database: str = os.getenv("NEO4J_DATABASE", "neo4j")
    llm_provider: str = os.getenv("BACKEND_LLM_PROVIDER", "spark").strip().lower()
    spark_api_base_url: str = os.getenv(
        "SPARK_API_BASE_URL",
        "https://maas-api.cn-huabei-1.xf-yun.com/v2",
    ).rstrip("/")
    spark_api_password: str = SPARK_API_PASSWORD
    spark_model: str = os.getenv("SPARK_MODEL", "xsparkx2")
    spark_transport: str = os.getenv("SPARK_TRANSPORT", "auto")
    spark_ws_url: str = os.getenv(
        "SPARK_WS_URL",
        "wss://maas-api.cn-huabei-1.xf-yun.com/v1.1/chat",
    )
    spark_ws_domain: str = os.getenv("SPARK_WS_DOMAIN", "xsparkx2")
    spark_app_id: str = os.getenv("SPARK_APP_ID", "")
    spark_api_key: str = SPARK_API_KEY
    spark_api_secret: str = SPARK_API_SECRET
    spark_timeout_seconds: float = float(
        os.getenv("SPARK_TIMEOUT_SECONDS", "90")
    )
    spark_max_tokens: int = int(os.getenv("SPARK_MAX_TOKENS", "6000"))
    spark_max_retries: int = int(os.getenv("SPARK_MAX_RETRIES", "1"))
    spark_learning_guide_timeout_seconds: float = float(
        os.getenv("SPARK_LEARNING_GUIDE_TIMEOUT_SECONDS", "90")
    )
    spark_learning_guide_max_tokens: int = int(
        os.getenv("SPARK_LEARNING_GUIDE_MAX_TOKENS", "800")
    )
    governed_jds_path: Path = Path(
        os.getenv(
            "GOVERNED_JDS_PATH",
            str(BACKEND_ROOT / "data" / "governed_jds.json"),
        )
    )
    knowledge_graph_store_path: Path = Path(
        os.getenv(
            "KNOWLEDGE_GRAPH_STORE_PATH",
            str(BACKEND_ROOT / "data" / "knowledge-graphs"),
        )
    )
    knowledge_graph_index_path: Path = Path(
        os.getenv(
            "KNOWLEDGE_GRAPH_INDEX_PATH",
            str(BACKEND_ROOT / "data" / "knowledge-graph-index.db"),
        )
    )
    # auto selects PostgreSQL in deployed/governance-enabled environments.
    knowledge_graph_sync_source: str = os.getenv(
        "KNOWLEDGE_GRAPH_SYNC_SOURCE", "auto"
    ).strip().lower()
    knowledge_graph_sync_concurrency: int = min(5, max(1, int(
        os.getenv("KNOWLEDGE_GRAPH_SYNC_CONCURRENCY", "1")
    )))
    emerging_role_rag_path: Path = Path(
        os.getenv(
            "EMERGING_ROLE_RAG_PATH",
            str(BACKEND_ROOT / "data" / "seed" / "emerging-role-rag"),
        )
    )
    emerging_role_agent_output_dir: Path = Path(
        os.getenv(
            "EMERGING_ROLE_AGENT_OUTPUT_DIR",
            str(BACKEND_ROOT / "data" / "emerging-role-radar" / "agent-analyses"),
        )
    )
    external_evidence_data_dir: Path = Path(
        os.getenv(
            "EXTERNAL_EVIDENCE_DATA_DIR",
            str(BACKEND_ROOT.parent / "Data"),
        )
    )
    role_prototype_output_path: Path = Path(
        os.getenv(
            "ROLE_PROTOTYPE_OUTPUT_PATH",
            str(
                BACKEND_ROOT
                / "data"
                / "emerging-role-radar"
                / "role-prototypes.json"
            ),
        )
    )
    emerging_role_cutoff_date: str = os.getenv(
        "EMERGING_ROLE_CUTOFF_DATE", "2026-02-01"
    )
    knowledge_graph_sync_neo4j: bool = os.getenv(
        "KNOWLEDGE_GRAPH_SYNC_NEO4J",
        "false",
    ).strip().lower() in {"1", "true", "yes", "on"}
    database_url: str = os.getenv(
        "BACKEND_DATABASE_URL", DEFAULT_PRIMARY_DATABASE_URL
    )
    database_auto_create_schema: bool = _primary_database_auto_create_schema()
    governance_storage_enabled: bool = os.getenv(
        "GOVERNANCE_STORAGE_ENABLED", "false"
    ).strip().lower() in {"1", "true", "yes", "on"}
    governance_storage_strict: bool = os.getenv(
        "GOVERNANCE_STORAGE_STRICT", "false"
    ).strip().lower() in {"1", "true", "yes", "on"}
    governance_storage_database_url: str = _unified_governance_database_url()
    evidence_storage_database_url: str = (
        os.getenv("BACKEND_DATABASE_URL", "").strip()
        if os.getenv("BACKEND_DATABASE_URL", "").strip().startswith(("postgresql", "postgres"))
        else os.getenv(
            "EVIDENCE_STORAGE_DATABASE_URL", _unified_governance_database_url()
        ).strip()
    )
    evidence_llm_concurrency: int = min(
        20, max(1, int(os.getenv("EVIDENCE_LLM_CONCURRENCY", "20")))
    )
    resume_storage_dir: Path = Path(
        os.getenv("BACKEND_RESUME_STORAGE_DIR", str(BACKEND_ROOT / "storage" / "resumes"))
    )
    max_resume_size_bytes: int = int(
        os.getenv("BACKEND_MAX_RESUME_SIZE_BYTES", str(15 * 1024 * 1024))
    )
    demo_user_id: str = os.getenv("BACKEND_DEMO_USER_ID", "demo_candidate")
    auth_lookup_secret: str = os.getenv(
        "AUTH_LOOKUP_SECRET", "rolepulse-development-lookup-secret"
    )
    auth_cookie_name: str = os.getenv("AUTH_COOKIE_NAME", "rolepulse_session")
    auth_cookie_secure: bool = os.getenv(
        "AUTH_COOKIE_SECURE", "false"
    ).strip().lower() in {"1", "true", "yes", "on"}
    auth_session_hours: int = int(os.getenv("AUTH_SESSION_HOURS", "8"))
    auth_remember_days: int = int(os.getenv("AUTH_REMEMBER_DAYS", "14"))
    auth_max_failed_logins: int = int(os.getenv("AUTH_MAX_FAILED_LOGINS", "5"))
    auth_lock_minutes: int = int(os.getenv("AUTH_LOCK_MINUTES", "15"))
    auth_candidate_account: str = os.getenv("AUTH_CANDIDATE_ACCOUNT", "").strip()
    auth_candidate_password: str = os.getenv("AUTH_CANDIDATE_PASSWORD", "")
    auth_hr_account: str = os.getenv("AUTH_HR_ACCOUNT", "").strip()
    auth_hr_password: str = os.getenv("AUTH_HR_PASSWORD", "")
    auth_admin_account: str = os.getenv("AUTH_ADMIN_ACCOUNT", "").strip()
    auth_admin_password: str = os.getenv("AUTH_ADMIN_PASSWORD", "")
    seed_data_dir: Path = Path(
        os.getenv("BACKEND_SEED_DATA_DIR", str(BACKEND_ROOT / "data" / "seed"))
    )
    enable_ocr: bool = os.getenv("BACKEND_ENABLE_OCR", "true").lower() == "true"
    # Layout normalisation never rewrites resume facts; it may only regroup and
    # reorder existing lines into sections. Disabled by default so a plain
    # install never sends resume text to a model.
    resume_layout_normalize: bool = (
        os.getenv("BACKEND_RESUME_LAYOUT_NORMALIZE", "false").lower() == "true"
    )
    resume_layout_normalize_timeout_seconds: float = float(
        os.getenv("BACKEND_RESUME_LAYOUT_NORMALIZE_TIMEOUT_SECONDS", "30")
    )
    resume_semantic_enrichment: bool = (
        os.getenv("BACKEND_RESUME_SEMANTIC_ENRICHMENT", "false").lower() == "true"
    )
    resume_semantic_timeout_seconds: float = float(
        os.getenv("BACKEND_RESUME_SEMANTIC_TIMEOUT_SECONDS", "45")
    )
    resume_full_context_extraction: bool = (
        os.getenv("BACKEND_RESUME_FULL_CONTEXT_EXTRACTION", "true").lower() == "true"
    )
    resume_full_extraction_timeout_seconds: float = float(
        os.getenv("BACKEND_RESUME_FULL_EXTRACTION_TIMEOUT_SECONDS", "120")
    )
    resume_llm_base_url: str = spark_api_base_url if USE_SPARK_FOR_RESUMES else os.getenv(
        "BACKEND_RESUME_LLM_BASE_URL", ""
    ).strip().rstrip("/")
    resume_llm_api_key: str = spark_api_password if USE_SPARK_FOR_RESUMES else os.getenv("BACKEND_RESUME_LLM_API_KEY", "").strip()
    resume_llm_model: str = spark_model if USE_SPARK_FOR_RESUMES else os.getenv(
        "BACKEND_RESUME_LLM_MODEL", "deepseek-chat"
    ).strip()
    ocr_min_text_chars: int = int(os.getenv("BACKEND_OCR_MIN_TEXT_CHARS", "80"))
    ocr_max_pages: int = int(os.getenv("BACKEND_OCR_MAX_PAGES", "12"))
    ocr_dpi: int = int(os.getenv("BACKEND_OCR_DPI", "180"))
    libreoffice_executable: str | None = os.getenv("BACKEND_LIBREOFFICE_EXECUTABLE")
    libreoffice_timeout_seconds: int = int(
        os.getenv("BACKEND_LIBREOFFICE_TIMEOUT_SECONDS", "120")
    )
    docx_max_entries: int = int(os.getenv("BACKEND_DOCX_MAX_ENTRIES", "2048"))
    docx_max_entry_bytes: int = int(
        os.getenv("BACKEND_DOCX_MAX_ENTRY_BYTES", str(32 * 1024 * 1024))
    )
    docx_max_uncompressed_bytes: int = int(
        os.getenv("BACKEND_DOCX_MAX_UNCOMPRESSED_BYTES", str(64 * 1024 * 1024))
    )
    docx_max_compression_ratio: float = float(
        os.getenv("BACKEND_DOCX_MAX_COMPRESSION_RATIO", "200")
    )
    cors_origins: list[str] = field(
        default_factory=lambda: _csv_env(
            "BACKEND_CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        )
    )


    @property
    def generation_model(self) -> str:
        return self.resume_llm_model if self.llm_provider == "deepseek" else self.spark_model

    @property
    def generation_label(self) -> str:
        return "DeepSeek" if self.llm_provider == "deepseek" else "星火"


settings = Settings()
