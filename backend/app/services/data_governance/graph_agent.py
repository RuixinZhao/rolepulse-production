"""Interpret graph requests and create tamper-evident, short-lived plans."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from typing import Any

_WRITE = re.compile(r"增加|新增|添加|加入|加上|加个|加一项|加一个|删除|移除|去掉|修改|更名|改名|重命名|更改|调整|设为|改成|改为|回退|回滚|还原|恢复")
_REVERSE = (
    r"(.+?)(?:技能)?(?:和|与|跟)(?:什么|哪些|哪个)岗位(?:有关系|有关联|有关|相关|关联)",
    r"(.+?)(?:技能)?(?:对应|关联|适用(?:于)?|涉及)(?:的)?(?:哪些|什么|哪个)岗位",
    r"(?:哪些|什么|哪个)岗位(?:会用到|用到|需要|要求|涉及|使用|关联)\s*(.+?)(?:这项技能|技能)?",
)

def is_write_request(text: str) -> bool:
    return bool(_WRITE.search(text))

def interpret(text: str, role_names: list[str]) -> dict[str, Any] | None:
    """Recognize direct Chinese instructions; ambiguity never triggers a write."""
    if re.search(r"不要|别|不能|不想|无需|不需要|取消|禁止|然后|并且|同时|并(?:增加|添加|删除|移除|修改|回退)", text):
        return None
    if not is_write_request(text):
        question = re.sub(r"^(?:请问|请帮我|帮我|请)?(?:查一下|查询|看看)?\s*", "", text.strip()).rstrip("呢吗呀？?。！! ")
        for pattern in _REVERSE:
            match = re.fullmatch(pattern, question)
            if match and (term := match[1].strip(" “”‘’\"'")):
                return {"action": "skill_roles", "query": term}
    found = sorted((name for name in role_names if name and name in text), key=len, reverse=True)
    if not found:
        query = re.fullmatch(r"\s*(?:查询|搜索|查找|查一下|查看)\s*[“\"‘']?(.+?)[”\"’']?\s*(?:技能|岗位|职责|节点)?[。！!\s]*", text)
        if query and query.group(1).strip():
            return {"action": "search", "query": query.group(1).strip()}
        return None
    role = found[0]
    if any(name not in role for name in found[1:]):
        return None
    if re.search(r"查询|搜索|查找|查看|查一下|哪些|什么|多少|有无|是否|有没有|列出|展示", text) and not is_write_request(text):
        if re.search(r"版本|历史", text):
            scope = "versions"
        elif re.search(r"证据|来源", text):
            scope = "evidence"
        elif re.search(r"技能|能力", text):
            scope = "skills"
        elif re.search(r"职责", text):
            scope = "responsibilities"
        else:
            scope = "graph"
        return {"action": "query", "role_name": role, "scope": scope}
    version = re.search(r"(?:回退|还原|恢复|回滚).*?(?:到|至)\s*(?:版本\s*)?v?\s*(\d+)\s*(?:版本)?", text, re.I)
    if version:
        return {"action": "rollback", "role_name": role, "version": int(version.group(1))}
    if re.search(r"删除|移除|去掉", text) and re.search(r"技能|职责", text):
        return {"action": "delete_node", "role_name": role, "node_kind": "responsibility" if "职责" in text else "skill", "node_text": text}
    field_change = re.search(r"(岗位定义|岗位描述|职责说明|职责描述|职责的说明|职责的描述)\s*(?:修改|更改|调整|改|设定|设置)\s*(?:为|成|到)\s*[“\"‘']?(.+?)[”\"’']?[。！!\s]*$", text)
    if field_change:
        value = field_change.group(2).strip(" ：: \"'“”‘’。！!")
        if not value or len(value) > 2000:
            return None
        is_role = field_change.group(1).startswith("岗位")
        return {"action": "update_node", "role_name": role, "node_kind": "role" if is_role else "responsibility", "node_text": text[:field_change.start()], "field": "definition" if is_role else "description", "value": value}
    weight = re.search(r"(?:权重)\s*(?:从\s*\d+(?:\.\d+)?\s*)?(?:调整|修改|改|设|设置)?\s*(?:为|到|成|至)\s*(\d+(?:\.\d+)?)(\s*%|\s*％)?", text)
    if weight and re.search(r"技能|能力", text):
        value = float(weight.group(1)) / (100 if weight.group(2) else 1)
        if 0 <= value <= 1:
            return {"action": "update_requirement", "role_name": role, "node_text": text[:weight.start()], "changes": {"weight": value}}
        return None
    level = re.search(r"(?:技能)?(?:要求)?等级\s*(?:调整|修改|更改|改|设|设置)?\s*(?:为|到|成|至)\s*[Ll]?([1-4])(?:级)?", text)
    if level and re.search(r"技能|能力", text):
        return {"action": "update_requirement", "role_name": role, "node_text": text[:level.start()], "changes": {"required_level": int(level.group(1))}}
    req_type = re.search(r"(?:设为|改为|调整为|修改为)\s*(必备|可选)(?:技能)?", text)
    if req_type and re.search(r"技能|能力", text[:req_type.start()]):
        return {"action": "update_requirement", "role_name": role, "node_text": text[:req_type.start()], "changes": {"requirement_type": "required" if req_type.group(1) == "必备" else "optional"}}
    rename = re.search(r"(?:改名|更名|重命名|改|修改名称|修改)(?:为|成|叫|至)\s*[“\"‘']?(.+?)[”\"’']?[。！!\s]*$", text)
    if rename:
        value = rename.group(1).strip(" ：: \"'“”‘’。！!")
        if not value or len(value) > 120:
            return None
        prefix = text[:rename.start()]
        if "职责" in prefix:
            kind = "responsibility"
        elif "技能" in prefix:
            kind = "skill"
        elif re.search(r"岗位(?:名称|名字|名)", prefix):
            kind = "role"
        else:
            return None
        return {"action": "rename_node", "role_name": role, "node_kind": kind, "node_text": text[:rename.start()], "new_name": value}
    responsibility = re.search(r"(?:增加|新增|添加)\s*(?:岗位)?\s*(?:的)?\s*[“\"‘']?(.+?)[”\"’']?\s*职责\s*[,，；;]\s*(?:职责)?说明\s*(?:为|是|：|:)\s*(.+?)[。！!\s]*$", text.replace(role, "", 1))
    if responsibility:
        name = re.sub(r"^(?:岗位)?的\s*", "", responsibility.group(1).strip(" ：: \"'“”‘’。！!"))
        description = responsibility.group(2).strip(" ：: \"'“”‘’。！!")
        if name and description and len(name) <= 120 and len(description) <= 2000:
            return {"action": "add_responsibility", "role_name": role, "name": name, "description": description}
    if re.search(r"(?:增加|新增|添加|加入|加上|加个|加一项|加一个)", text):
        clean = text.replace(role, "", 1)
        patterns = [
            r"(?:增加|新增|添加|加入|加上|加个|加一项|加一个)\s*(?:岗位)?\s*(?:的)?\s*[“\"‘']?(.+?)[”\"’']?\s*技能(?:节点)?[。！!\s]*$",
            r"(?:增加|新增|添加|加入|加上)\s*(?:一项|一个)?\s*技能\s*[：:为]?\s*[“\"‘']?(.+?)[”\"’']?[。！!\s]*$",
            r"(?:增加|新增|添加|加入|加上)\s*(?:岗位)?\s*(?:的)?\s*[“\"‘']?(.+?)[”\"’']?\s*(?:到|至)\s*(?:该)?岗位[。！!\s]*$",
        ]
        for pattern in patterns:
            match = re.search(pattern, clean)
            if match:
                skill = match.group(1).strip(" ：: \"'“”‘’。！!")
                skill = re.sub(r"^(?:岗位)?的\s*", "", skill)
                if skill and len(skill) <= 120 and not re.search(r"(?:删除|修改|回退|以及|然后|并且)", skill):
                    return {"action": "add_skill", "role_name": role, "skill_name": skill}
    return None


def sign_plan(plan: dict[str, Any], user_id: str, secret: str) -> str:
    payload = {**plan, "user_id": user_id, "expires_at": int(time.time()) + 600}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    signature = hmac.new(secret.encode(), raw, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(raw + signature).decode()


def verify_plan(token: str, user_id: str, secret: str) -> dict[str, Any]:
    try:
        blob = base64.b64decode(token.encode(), altchars=b"-_", validate=True)
        raw, signature = blob[:-32], blob[-32:]
        expected = hmac.new(secret.encode(), raw, hashlib.sha256).digest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        plan = json.loads(raw)
        if plan["user_id"] != user_id or plan["expires_at"] < int(time.time()):
            raise ValueError
        return plan
    except (ValueError, KeyError, TypeError, UnicodeError) as error:
        raise ValueError("操作计划无效或已过期，请重新解析") from error
