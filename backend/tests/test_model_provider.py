import asyncio
from dataclasses import replace
import httpx
import pytest
from app.core.config import settings
from app.integrations.spark import SparkClient, SparkConfigurationError
from app.integrations.spark_factory import build_spark_client

def test_provider_factory_preserves_spark_and_selects_existing_deepseek():
    cfg = replace(settings, llm_provider='deepseek', resume_llm_api_key='synthetic', resume_llm_model='deepseek-chat', resume_llm_base_url='https://api.deepseek.com')
    client = build_spark_client(cfg)
    assert client._provider == 'deepseek'
    assert client._model == 'deepseek-chat'
    with pytest.raises(SparkConfigurationError):
        build_spark_client(replace(cfg, resume_llm_api_key=''))
    with pytest.raises(SparkConfigurationError):
        build_spark_client(replace(cfg, llm_provider='unknown'))
    assert build_spark_client(replace(settings, llm_provider='spark', spark_transport='http', spark_api_password='synthetic'))._provider == 'spark'

@pytest.mark.parametrize('schema', [None, {'type':'object','properties':{'ok':{'type':'boolean'}}}])
def test_deepseek_wire_format_without_spark_extensions(schema):
    import json
    system_prompt = '从招聘证据中提取岗位职责。'
    user_prompt = '{"documents":[]}'
    def handler(request):
        payload=json.loads(request.content)
        assert payload['model']=='deepseek-chat'
        assert 'top_k' not in payload and 'tool_calls_switch' not in payload
        instructions, evidence = payload['messages']
        assert evidence == {'role': 'user', 'content': user_prompt}
        if schema:
            assert instructions['content'] == system_prompt
            assert payload['tool_choice']['function']['name']=='emit_role_graph_draft'
            message={'tool_calls':[{'function':{'arguments':'{"ok":true}'}}]}
        else:
            assert payload['response_format']=={'type':'json_object'}
            assert 'json' in instructions['content'].lower()
            assert system_prompt in instructions['content']
            message={'content':'{"ok":true}'}
        return httpx.Response(200,json={'choices':[{'message':message}]})
    async def run():
        client=SparkClient(provider='deepseek', api_password='synthetic', base_url='https://api.deepseek.com',model='deepseek-chat', transport=httpx.MockTransport(handler))
        try: assert await client.generate_json(system_prompt=system_prompt,user_prompt=user_prompt,response_schema=schema)=={'ok':True}
        finally: await client.aclose()
    asyncio.run(run())


def test_health_discloses_separate_destinations_without_secret_configuration(monkeypatch):
    from app.api.v1.endpoints.evaluation_ops import health

    config = replace(
        settings, llm_provider="spark", spark_transport="websocket", spark_app_id="synthetic",
        spark_api_key="synthetic", spark_api_secret="synthetic",
        spark_ws_url="wss://spark-api.xf-yun.com/v1.1/chat",
        resume_semantic_enrichment=True, resume_llm_base_url="https://api.deepseek.com/v1",
        resume_llm_api_key="secret-for-this-test", resume_llm_model="another-model-name",
    )
    monkeypatch.setattr(health, "settings", config)
    result = asyncio.run(health.health_check())["data"]
    assert result == {
        "status": "ok", "service": "jobgraph-kg-backend", "mode": "competition_demo",
        "active_model_provider": "spark", "resume_model_provider": "deepseek",
    }


@pytest.mark.parametrize(("changes", "expected"), [
    ({}, "rules"),
    ({"resume_semantic_enrichment": True}, "rules"),
    ({"resume_layout_normalize": True}, "spark"),
    ({"resume_layout_normalize": True, "resume_semantic_enrichment": True}, "rules"),
    ({"resume_layout_normalize": True, "resume_llm_base_url": "https://api.deepseek.com"}, "rules"),
    ({"resume_semantic_enrichment": True, "resume_llm_base_url": "invalid", "resume_llm_api_key": "synthetic"}, "unknown"),
    ({"resume_layout_normalize": True, "resume_llm_base_url": "https://api.deepseek.com.example.net/deepseek", "resume_llm_api_key": "synthetic"}, "custom"),
])
def test_resume_provider_tracks_the_enabled_parse_steps(changes, expected):
    from app.integrations.llm.providers import configured_resume_provider

    baseline = replace(
        settings, resume_full_context_extraction=True, resume_semantic_enrichment=False,
        resume_layout_normalize=False, resume_llm_base_url="", resume_llm_api_key="",
        spark_api_base_url="https://maas-api.cn-huabei-1.xf-yun.com/v2", spark_api_password="synthetic",
    )
    assert configured_resume_provider(replace(baseline, **changes)) == expected


@pytest.mark.parametrize(("changes", "expected"), [
    ({}, "deepseek"),
    ({"resume_llm_api_key": ""}, "unknown"),
    ({"llm_provider": "unconfigured"}, "unknown"),
    ({"resume_llm_base_url": "https://gateway.example.com/api.deepseek.com"}, "custom"),
])
def test_generation_provider_uses_the_actual_transport_host(changes, expected):
    from app.integrations.llm.providers import configured_generation_provider

    baseline = replace(settings, llm_provider="deepseek", resume_llm_base_url="https://api.deepseek.com/v1", resume_llm_api_key="synthetic")
    assert configured_generation_provider(replace(baseline, **changes)) == expected
