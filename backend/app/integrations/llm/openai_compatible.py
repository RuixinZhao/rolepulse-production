import json
from urllib import request


class OpenAICompatibleEnricher:
    def __init__(self, base_url: str | None, api_key: str | None, model: str) -> None:
        self._base_url = base_url
        self._api_key = api_key
        self._model = model

    @property
    def enabled(self) -> bool:
        return bool(self._base_url and self._api_key)

    def request_json(self, prompt: str, *, timeout: float = 30) -> dict | None:
        """Public structured-output entrypoint with an explicit timeout."""

        return self._request_json(prompt, timeout=timeout)

    def _request_json(self, prompt: str, timeout: float = 30) -> dict | None:
        if not self.enabled:
            return None
        body = json.dumps({
            "model": self._model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": prompt}],
        }).encode("utf-8")
        http_request = request.Request(
            self._base_url.rstrip("/") + "/chat/completions",
            data=body,
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with request.urlopen(http_request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return json.loads(payload["choices"][0]["message"]["content"])
        except (OSError, KeyError, ValueError, json.JSONDecodeError):
            return None

    def enrich(self, text: str) -> dict | None:
        prompt = (
            "从以下简历文本抽取结构化 JSON。只返回文本中有证据的内容，禁止推测。"
            "字段为 basic_info、education、experience、projects、industries。"
            "basic_info 只使用 name、title、phone、email、gender、education_level、graduation_school；"
            "未出现的字段传空字符串。\n\n"
            + text[:16000]
        )
        return self._request_json(prompt)

    def analyze_evidence(
        self, text: str, candidates: list[dict]
    ) -> dict[str, dict]:
        if not candidates or not self.enabled:
            return {}
        prompt = (
            "你是简历证据审计器。请判断候选证据是否真正支持对应技能，不要自行打总分。"
            "只返回 JSON，格式为 {\"items\":[{\"skill_id\":\"...\","
            "\"support\":\"direct|partial|indirect|unsupported\","
            "\"contribution\":\"clear|shared|unclear\","
            "\"outcome\":\"verified|specific|none\",\"summary\":\"一句话依据\"}]}。"
            "support 判断技能与项目任务的语义关系；contribution 判断个人责任；"
            "outcome 判断是否有具体或可验证成果。必须严格依据原文。\n\n"
            f"候选证据：{json.dumps(candidates, ensure_ascii=False)}\n\n"
            f"简历原文：{text[:14000]}"
        )
        payload = self._request_json(prompt)
        items = payload.get("items", []) if isinstance(payload, dict) else []
        result: dict[str, dict] = {}
        for item in items:
            if not isinstance(item, dict) or not item.get("skill_id"):
                continue
            result[str(item["skill_id"])] = item
        return result
