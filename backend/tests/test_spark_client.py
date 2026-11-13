from __future__ import annotations

import json
import unittest

import httpx

from app.integrations.spark import SparkClient


class SparkClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_forces_function_call_and_reads_structured_arguments(self):
        captured: dict = {}

        async def handler(request: httpx.Request) -> httpx.Response:
            captured.update(json.loads(request.content))
            return httpx.Response(
                200,
                request=request,
                json={
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "emit_role_graph_draft",
                                            "arguments": '{"ok":true}',
                                        },
                                    }
                                ],
                            }
                        }
                    ]
                },
            )

        client = SparkClient(
            api_password="test-password",
            base_url="https://spark.test/v1",
            model="xsparkx2",
            transport=httpx.MockTransport(handler),
        )

        result = await client.generate_json(
            system_prompt="system",
            user_prompt="user",
            response_schema={
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
            },
            max_tokens=321,
        )

        self.assertEqual(result, {"ok": True})
        self.assertEqual(captured["max_tokens"], 321)
        self.assertNotIn("response_format", captured)
        self.assertTrue(captured["tool_calls_switch"])
        self.assertEqual(captured["tool_choice"], "required")

    def test_extract_json_accepts_object_arguments_from_tool_call(self):
        result = SparkClient._extract_json_object(
            {
                "choices": [
                    {
                        "message": {
                            "tool_calls": {
                                "function": {
                                    "arguments": {"definition": "示例岗位"}
                                }
                            }
                        }
                    }
                ]
            }
        )

        self.assertEqual(result, {"definition": "示例岗位"})


    def test_extract_json_decodes_double_encoded_function_arguments(self):
        result = SparkClient._extract_json_object(
            {
                "choices": [
                    {
                        "message": {
                            "tool_calls": [
                                {
                                    "function": {
                                        "arguments": '"{\\"ok\\": true}"'
                                    }
                                }
                            ]
                        }
                    }
                ]
            }
        )

        self.assertEqual(result, {"ok": True})


if __name__ == "__main__":
    unittest.main()
