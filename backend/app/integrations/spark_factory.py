"""Build the configured iFlytek Spark transport for backend services."""

from __future__ import annotations

from app.core.config import Settings
from app.integrations.spark import (
    SparkClient,
    SparkConfigurationError,
    SparkWebSocketClient,
)


def build_spark_client(
    settings: Settings,
    *,
    max_retries: int | None = None,
    timeout_seconds: float | None = None,
) -> SparkClient | SparkWebSocketClient | None:
    """Return an authenticated Spark client, or None when no credentials exist."""

    if settings.llm_provider not in {"spark", "deepseek"}:
        raise SparkConfigurationError("BACKEND_LLM_PROVIDER 必须是 spark 或 deepseek")
    if settings.llm_provider == "deepseek":
        if not settings.resume_llm_api_key.strip():
            raise SparkConfigurationError("尚未配置 DeepSeek 服务端密钥")
        return SparkClient(
            provider="deepseek", api_password=settings.resume_llm_api_key,
            base_url=settings.resume_llm_base_url, model=settings.resume_llm_model,
            timeout_seconds=settings.spark_timeout_seconds if timeout_seconds is None else timeout_seconds,
            max_tokens=min(settings.spark_max_tokens, 8192),
            max_retries=settings.spark_max_retries if max_retries is None else max_retries,
        )
    transport = settings.spark_transport.strip().lower()
    if transport not in {"auto", "http", "websocket"}:
        raise SparkConfigurationError(
            "SPARK_TRANSPORT 只能是 auto、http 或 websocket"
        )

    has_http_credentials = bool(settings.spark_api_password.strip())
    has_websocket_credentials = all(
        value.strip()
        for value in (
            settings.spark_app_id,
            settings.spark_api_key,
            settings.spark_api_secret,
        )
    )

    if transport in {"auto", "http"} and has_http_credentials:
        return SparkClient(
            api_password=settings.spark_api_password,
            base_url=settings.spark_api_base_url,
            model=settings.spark_model,
            timeout_seconds=settings.spark_timeout_seconds if timeout_seconds is None else timeout_seconds,
            max_tokens=settings.spark_max_tokens,
            max_retries=settings.spark_max_retries if max_retries is None else max_retries,
        )

    if transport == "http":
        raise SparkConfigurationError(
            "尚未配置 SPARK_API_PASSWORD（格式为 APIKey:APISecret）"
        )

    if transport in {"auto", "websocket"} and has_websocket_credentials:
        return SparkWebSocketClient(
            app_id=settings.spark_app_id,
            api_key=settings.spark_api_key,
            api_secret=settings.spark_api_secret,
            ws_url=settings.spark_ws_url,
            domain=settings.spark_ws_domain,
            timeout_seconds=settings.spark_timeout_seconds if timeout_seconds is None else timeout_seconds,
            max_tokens=settings.spark_max_tokens,
            max_retries=settings.spark_max_retries if max_retries is None else max_retries,
        )

    if transport == "websocket":
        raise SparkConfigurationError(
            "尚未完整配置 SPARK_APP_ID、SPARK_API_KEY、SPARK_API_SECRET"
        )

    return None


__all__ = ["build_spark_client"]
