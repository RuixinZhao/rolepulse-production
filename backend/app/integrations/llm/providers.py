"""Public identities for the configured generation and resume request destinations."""

from urllib.parse import urlsplit

from app.core.config import Settings
from app.integrations.spark import SparkConfigurationError, SparkWebSocketClient
from app.integrations.spark_factory import build_spark_client


def _provider_for_endpoint(url: str) -> str:
    try:
        endpoint = urlsplit(url)
        host = (endpoint.hostname or "").lower().rstrip(".")
    except ValueError:
        return "unknown"
    if not host or endpoint.scheme not in {"https", "http", "wss"}:
        return "unknown"
    if host == "api.deepseek.com":
        return "deepseek"
    if host in {"spark-api.xf-yun.com", "spark-api-open.xf-yun.com", "maas-api.cn-huabei-1.xf-yun.com"}:
        return "spark"
    return "custom"


def configured_generation_provider(config: Settings) -> str:
    # Constructing the transport validates the active credentials and performs no I/O.
    try:
        client = build_spark_client(config)
    except (SparkConfigurationError, ValueError):
        return "unknown"
    if client is None:
        return "unknown"
    if isinstance(client, SparkWebSocketClient):
        return _provider_for_endpoint(config.spark_ws_url)
    return _provider_for_endpoint(
        config.resume_llm_base_url if config.llm_provider == "deepseek" else config.spark_api_base_url
    )


def configured_resume_provider(config: Settings) -> str:
    # A document can fall back to rules even when an external recipient is configured.
    if config.resume_semantic_enrichment and config.resume_llm_base_url and config.resume_llm_api_key:
        return _provider_for_endpoint(config.resume_llm_base_url)
    if config.resume_layout_normalize and not (config.resume_full_context_extraction and config.resume_semantic_enrichment):
        if config.resume_llm_base_url:
            if config.resume_llm_api_key:
                return _provider_for_endpoint(config.resume_llm_base_url)
        elif config.spark_api_base_url and (config.spark_api_password or config.spark_api_key):
            return _provider_for_endpoint(config.spark_api_base_url)
    return "rules"
