"""Natural-language planning and confirmed, versioned graph operations."""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import unicodedata
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ValidationError

from app.api.dependencies import get_current_user
from app.core.config import settings
from app.domain.auth.models import AuthUser
from app.api.v1.endpoints.panorama_graph.graph import (
    _refresh_graph_projections, _refresh_local_graph_index, graph_index, mutation_service, require_graph_admin_role, sync_manager,
)
from app.schemas.data_governance.knowledge_graph_mutation import KnowledgeGraphNodeUpdate
from app.schemas.data_governance.knowledge_graph import KnowledgeGraphValidationError, SkillCategory
from app.services.auth import ORGANIZATION_ROLES, ROLE_ADMIN
from app.services.data_governance.skill_weights import published_for_role, published_role_summaries, weight_snapshot
from app.services.data_governance.graph_agent import is_write_request, interpret, sign_plan, verify_plan
from app.services.data_governance.knowledge_graph_mutation import (
    KnowledgeGraphMutationConflictError, KnowledgeGraphMutationNotFoundError,
)

router = APIRouter()


class AgentRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    weight_role_id: str | None = Field(default=None, min_length=1, max_length=200)


class SelectedSkillRequest(BaseModel):
    graph_id: str = Field(min_length=1, max_length=200)
    action: Literal["add_skill", "update_weight"]
    name: str | None = Field(default=None, max_length=120)
    category: SkillCategory = "domain"
    node_id: str | None = Field(default=None, max_length=200)
    weight: float | None = Field(default=None, ge=0, le=1)


def _skill_roles(graphs, term: str) -> dict[str, Any]:
    # A skill in a vocabulary alone is not a job requirement.
    targets = []
    for graph in graphs:
        skills = {s.id: s for s in graph.skills if term.casefold() in
                  {n.strip().casefold() for n in (s.name, *s.aliases)}}
        for edge in graph.requirements:
            if edge.skill_id in skills:
                skill = skills[edge.skill_id]
                targets.append({"graph_id": graph.graph_id, "node_id": skill.id,
                                "label": graph.role.name, "skill": skill.name,
                                "status": graph.version_meta.status, "version": graph.version_meta.content_version,
                                "requirement_type": edge.requirement_type, "weight": edge.weight,
                                "evidence_count": len(edge.evidence_ids)})
    count = len({t["graph_id"] for t in targets})
    return {"kind": "query", "description": f"有 {count} 个岗位图谱关联技能“{term}”",
            "details": [] if targets else ["没有找到对应的岗位技能关系，请核对技能名称或别名。"],
            "targets": targets, "source": "岗位技能关系", "token": None}


@router.post("/selected-plan")
def selected_skill_plan(payload: SelectedSkillRequest, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    require_graph_admin_role(user)
    try:
        graph = mutation_service._load_latest(payload.graph_id)
    except KnowledgeGraphMutationNotFoundError as error:
        raise HTTPException(404, str(error)) from error
    except KnowledgeGraphMutationConflictError as error:
        raise HTTPException(409, str(error)) from error
    plan = {"graph_id": graph.graph_id, "role_name": graph.role.name, "graph_signature": _signature(graph)}
    if payload.action == "add_skill":
        name = (payload.name or "").strip()
        if not name:
            raise HTTPException(422, "请填写技能名称")
        if any(name.casefold() in {v.casefold() for v in (s.name, *s.aliases)} for s in graph.skills):
            raise HTTPException(409, "该图谱已包含此技能")
        plan.update(action="add_skill", skill_name=name, category=payload.category)
        description = f"为“{graph.role.name}”新增技能“{name}”"
        detail = "新增可选岗位技能关系，等级 2、权重 0.5，证据待补。"
    else:
        node = next((s for s in graph.skills if s.id == payload.node_id), None)
        edge = next((r for r in graph.requirements if r.skill_id == payload.node_id), None)
        if node is None or edge is None:
            raise HTTPException(404, "当前图谱没有所选岗位技能关系")
        if payload.weight is None or edge.weight == payload.weight:
            raise HTTPException(422, "请输入有变化的权重（0 到 1）")
        plan.update(action="update_requirement", node_id=node.id, changes={"weight": payload.weight})
        description = f"调整“{graph.role.name}”对“{node.name}”的要求"
        detail = f"权重：{edge.weight} → {payload.weight}；技能 ID：{node.id}"
    return {"kind": "mutation", "description": description,
            "details": [detail, f"基于 {graph.graph_id} 生成新草稿，原版本保留。"],
            "source": "所选图谱与节点", "graph_id": graph.graph_id,
            "token": sign_plan(plan, str(user.id), settings.auth_lookup_secret)}


class ExecuteRequest(BaseModel):
    token: str = Field(min_length=1, max_length=10000)


def _signature(graph: Any) -> str:
    return hashlib.sha256(graph.model_dump_json().encode("utf-8")).hexdigest()


def _mentions(text: str, name: str) -> bool:
    # C, C++, C# and Java/JavaScript must not select each other on a write.
    return bool(name and re.search(r"(?<![A-Za-z0-9_+#])" + re.escape(name) +
                                   r"(?![A-Za-z0-9_+#])", text, re.I))


_WEIGHT_TERM = re.compile(r"权重|占比|比重|份额|占多少")
_WEIGHT_QUERY_WORDS = re.compile(r"查询|查一下|看看|查看|展示|列出|多少|什么|哪些|如何|怎样|[？?]")
_WEIGHT_BOILERPLATE = re.compile(
    r"分别|各项|各个|每一项|每项|每个|每种|所有|全部|哪些|哪个|哪项|哪种|请问|请帮我|帮我|能否|能不能|"
    r"查询|查一下|查查|看看|看一下|看下|查看|展示|显示|列出|给我|告诉我|当前|目前|现在|这个|该岗位|"
    r"已发布|选中|岗位|的|技能|能力|要求|原始|权重|占比|比重|份额|百分比|分布|分配|情况|明细|排名|排行|排序|列表|总共|"
    r"快速|识别|想了解|想知道|我想|可以|看|具体|对应|相关|中|最高|最大|最低|最小|最重要|从高到低|"
    r"各自|各|都|为|是|有|所占|占|多少|什么|如何|怎样|请|呢|吗|一下|[，。！？、：:,%?！!（）()“”‘’\s]"
)


def _read_weights(text: str, role_id: str | None) -> dict[str, Any] | None:
    """Resolve live published names and stable selection without consulting a model."""
    normalized = unicodedata.normalize("NFKC", text).casefold()
    compact = "".join(normalized.split())
    if role_id:
        try:
            graph = published_for_role(sync_manager.repository, role_id)
        except LookupError:
            graph = None
        names = [graph.role.name] if graph is not None else []
    else:
        directory = published_role_summaries(sync_manager.repository)
        found = []
        for role in directory:
            key = "".join(unicodedata.normalize("NFKC", role["role_name"]).casefold().split())
            if key and key in compact:
                found.append((key, role))
        # A short job title may be contained in a more specific one.
        longest = max((key for key, _ in found), key=len, default="")
        remainder = compact.replace(longest, "", 1) if longest else compact
        matches = [role for key, role in found if key == longest or key in remainder]
        names = [role["role_name"] for role in matches]
        graph = published_for_role(sync_manager.repository, matches[0]["role_id"]) if len(matches) == 1 else None
    remaining = normalized
    for name in names:
        chars = "".join(unicodedata.normalize("NFKC", name).casefold().split())
        if chars:
            remaining = re.sub(r"\s*".join(re.escape(c) for c in chars), " ", remaining, count=1)
    mentions: dict[str, set[str]] = {}
    if graph is not None:
        for skill in graph.skills:
            for alias in (skill.name, *skill.aliases):
                name = unicodedata.normalize("NFKC", alias).casefold().strip()
                if _mentions(remaining, name):
                    mentions.setdefault(name, set()).add(skill.id)
    other = remaining
    for alias in sorted(mentions, key=len, reverse=True):
        other = other.replace(alias, " ")
    # Target names can contain operation words, e.g. “故障恢复”.
    if is_write_request(other) or re.search(r"权重\s*(?:设置|设定|设)?(?:为|到|至)\s*\d", other):
        if role_id or _WEIGHT_QUERY_WORDS.search(other):
            raise HTTPException(422, "请分别提交权重查询和修改。")
        return None  # Existing signed write-plan workflow.
    if not names:
        raise HTTPException(404, "没有定位到已发布的岗位权重。请使用完整岗位名称，或选择岗位后点击“查看已发布权重”。")
    if graph is None:
        raise HTTPException(409, "匹配到多个已发布岗位。请在下方选择具体岗位后点击“查看已发布权重”。")
    snapshot = weight_snapshot(graph)
    skills = snapshot["skills"]
    if any(len(ids) != 1 for ids in mentions.values()):
        raise HTTPException(409, "技能别名对应多个节点，请使用完整且唯一的技能名称。")
    if mentions:
        other = re.sub(r"以及|和|与|、", "", other)
    if _WEIGHT_BOILERPLATE.sub("", other).strip():
        raise HTTPException(422, "未识别指定的技能。请使用图谱中的技能名称或别名，或只查询该岗位的技能权重占比。")
    if mentions:
        selected_ids = set.union(*mentions.values())
        skills = [row for row in skills if row["skill_id"] in selected_ids]
        if selected_ids.difference(row["skill_id"] for row in skills):
            raise HTTPException(404, "指定技能未列入此岗位的已发布技能要求。")
    if skills and re.search(r"最高|最大|最重要|最低|最小", other):
        extreme = min if re.search(r"最低|最小", other) else max
        threshold = extreme(row["weight"] for row in skills)
        skills = [row for row in skills if row["weight"] == threshold]
    return {
        "kind": "query", "description": f"{graph.role.name} · 已发布技能权重（v{snapshot['version']}）",
        "details": [], "source": "已发布岗位图谱", "token": None, "graph_id": graph.graph_id,
        "weight_breakdown": {
            "role_id": graph.role.id, "graph_id": graph.graph_id, "version": snapshot["version"],
            "total_weight": snapshot["total_weight"], "requirement_count": len(snapshot["skills"]), "skills": skills,
        },
    }


def _resolve_node(graph: Any, text: str, kind: str) -> Any:
    candidates = graph.skills if kind == "skill" else graph.responsibilities
    text = text.replace(graph.role.name, "", 1)
    matches = []
    for node in candidates:
        names = [node.name, *(node.aliases if kind == "skill" else [])]
        matched = [name for name in names if _mentions(text, name)]
        if matched:
            matches.append((node, max(matched, key=len)))
    matches.sort(key=lambda item: len(item[1]), reverse=True)
    if not matches:
        raise HTTPException(status_code=404, detail=f"该岗位没有匹配的{'技能' if kind == 'skill' else '职责'}，请使用图谱中的完整名称。")
    if any(name.casefold() not in matches[0][1].casefold() for _, name in matches[1:]):
        raise HTTPException(status_code=409, detail="匹配到多个节点，请一次只指定一个完整名称。")
    # Equal names on distinct nodes are ambiguous even when their text is identical.
    if len(matches) > 1 and matches[0][1].casefold() == matches[1][1].casefold():
        raise HTTPException(status_code=409, detail="节点名称不唯一，请先在图谱治理中核实。")
    return matches[0][0]


def _query_graph(graph: Any, scope: str, text: str) -> tuple[str, list[str]]:
    if scope != "versions":
        remaining = text.replace(graph.role.name, "", 1)
        mentioned = [s for s in graph.skills if any(_mentions(remaining, n) for n in (s.name, *s.aliases))]
        if mentioned:
            lines = []
            for skill in mentioned:
                edge = next((r for r in graph.requirements if r.skill_id == skill.id), None)
                if not edge:
                    lines.append(f"{skill.name}：尚未建立岗位技能要求。")
                    continue
                lines.append(f"{skill.name} · {'必备' if edge.requirement_type == 'required' else '可选'} · 等级 {edge.required_level} · 权重 {edge.weight} · 证据 {len(edge.evidence_ids)} 条")
                if scope == "evidence":
                    lines.extend(f"{e.source_ref} · {e.excerpt}" for e in graph.evidences if e.id in edge.evidence_ids)
            return f"{graph.role.name} · {graph.graph_id}", lines
    if scope == "versions":
        versions = mutation_service.versions(graph.graph_id)
        return f"“{graph.role.name}”共有 {len(versions)} 个版本", [f"v{item.version_meta.content_version} · {item.graph_id} · {item.version_meta.status}" for item in versions]
    if scope == "evidence":
        return f"“{graph.role.name}”有 {len(graph.evidences)} 条证据", [f"{item.id} · {item.source_ref} · {item.observed_at} · {item.excerpt}" for item in graph.evidences[:50]]
    if scope == "responsibilities":
        return f"“{graph.role.name}”有 {len(graph.responsibilities)} 项职责", [f"{item.name}：{item.description}（证据：{', '.join(item.evidence_ids) or '暂无'}）" for item in graph.responsibilities[:50]]
    if scope == "skills":
        requirements = {item.skill_id: item for item in graph.requirements}
        lines = []
        for item in graph.skills[:50]:
            req = requirements.get(item.id)
            lines.append(f"{item.name} · {'必备' if req and req.requirement_type == 'required' else '可选' if req else '未关联'} · " + (f"等级 {req.required_level} · 权重 {req.weight} · 证据 {len(req.evidence_ids)} 条" if req else "待建立岗位关系"))
        return f"“{graph.role.name}”有 {len(graph.skills)} 项技能", lines
    return f"{graph.role.name} · {graph.graph_id}", [graph.role.definition, f"职责 {len(graph.responsibilities)} 项 · 技能 {len(graph.skills)} 项 · 证据 {len(graph.evidences)} 条 · 状态 {graph.version_meta.status}"]


async def _model_interpret(text: str, roles: list[str]) -> dict[str, Any] | None:
    # Names and values must be present in the input; the model may not invent
    # targets or assign IDs. Negative or compound instructions are rejected.
    if re.search(r"不要|别|不能|不想|无需|不需要|取消|禁止|然后|以及|并且|同时|并(?:增加|添加|删除|移除|修改|回退)", text):
        return None
    matches = [name for name in roles if name in text]
    matches.sort(key=len, reverse=True)
    if not matches or any(name not in matches[0] for name in matches[1:]):
        return None
    role = matches[0]
    client = None
    try:
        client = sync_manager._default_client()
        result = await asyncio.wait_for(client.generate_json(
            system_prompt="你是图谱操作意图解析器，只输出 JSON，绝不执行。支持 add_skill、rollback、delete_node、rename_node、update_requirement 和 query。字段 action、role_name、skill_name、node_name、node_kind、new_name、version、field、value、scope。node_kind 仅 skill 或 responsibility；field 仅 weight、required_level、requirement_type；scope 仅 graph、skills、responsibilities、evidence、versions。名称、数字必须来自用户原话，不得猜测；无法判断输出 unknown。",
            user_prompt=json.dumps({"用户原话": text, "唯一匹配岗位": role}, ensure_ascii=False),
            max_tokens=256,
        ), timeout=12)
        if result.get("role_name") != role:
            return None
        if result.get("action") == "add_skill" and re.search(r"增加|新增|添加|加入|加上", text):
            name = result.get("skill_name")
            if isinstance(name, str) and name.strip() and name.strip() in text and len(name.strip()) <= 120:
                return {"action": "add_skill", "role_name": role, "skill_name": name.strip()}
        if result.get("action") == "rollback" and re.search(r"回退|回滚|还原|恢复", text):
            version = result.get("version")
            if isinstance(version, int) and not isinstance(version, bool) and re.search(rf"(?<!\d){version}(?!\d)", text):
                return {"action": "rollback", "role_name": role, "version": version}
        node = result.get("node_name")
        kind = result.get("node_kind")
        if isinstance(node, str) and node.strip() and node.strip() in text and kind in {"skill", "responsibility"}:
            if result.get("action") == "delete_node" and re.search(r"删除|移除|去掉", text):
                return {"action": "delete_node", "role_name": role, "node_kind": kind, "node_text": node}
            new_name = result.get("new_name")
            if result.get("action") == "rename_node" and re.search(r"更名|改名|重命名|修改|改为|改成", text) and isinstance(new_name, str) and new_name.strip() and new_name.strip() in text and len(new_name.strip()) <= 120:
                return {"action": "rename_node", "role_name": role, "node_kind": kind, "node_text": node, "new_name": new_name.strip()}
        if result.get("action") == "query" and re.search(r"查询|搜索|查看|查一下|有哪些|列出|展示", text):
            scope = result.get("scope")
            if scope in {"graph", "skills", "responsibilities", "evidence", "versions"}:
                return {"action": "query", "role_name": role, "scope": scope}
    except Exception:
        return None
    finally:
        if client is not None and hasattr(client, "aclose"):
            await client.aclose()
    return None


@router.post("/plan")
async def plan_operation(payload: AgentRequest, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    if user.role not in ORGANIZATION_ROLES:
        raise HTTPException(403, "图谱 Agent 仅供企业 HR 与专家管理员使用")
    text = payload.text.strip()
    if payload.weight_role_id or _WEIGHT_TERM.search(text):
        result = _read_weights(text, payload.weight_role_id)
        if result is not None:
            return result
    graphs = sync_manager.repository.latest()
    names = list({item.role.name for item in graphs})
    intent = interpret(text, names)
    source = "规则识别"
    if intent is None and (is_write_request(text) or user.role == ROLE_ADMIN):
        require_graph_admin_role(user)
        intent = await _model_interpret(text, names)
        source = "模型解析"
    if intent is None:
        raise HTTPException(status_code=422, detail="未能确定目标。可问“哪些岗位需要 C++”或“查询某岗位有哪些技能”；修改时请指定岗位及节点。")
    if intent["action"] == "skill_roles":
        return _skill_roles(graphs, intent["query"])
    if intent["action"] == "query" and intent["scope"] == "versions":
        require_graph_admin_role(user)
    if intent["action"] == "search":
        _refresh_local_graph_index()
        matches = graph_index.search(intent["query"])
        return {"kind": "query", "description": f"找到 {len(matches)} 个匹配节点", "details": [f"{item.label} · {item.meta}" for item in matches], "source": source, "token": None}
    candidates = [item for item in graphs if item.role.name == intent["role_name"]]
    if intent["action"] == "query" and len(candidates) > 1:
        lines = []
        for graph in candidates:
            description, results = _query_graph(graph, intent["scope"], text)
            lines.append(
                f"【{graph.graph_id} · 岗位 ID {graph.role.id} · "
                f"{'已发布' if graph.version_meta.status == 'published' else '草稿'}】{description}"
            )
            lines.extend(results or ["当前没有相关记录。"])
        return {"kind": "query", "description": f"找到 {len(candidates)} 个同名岗位图谱，请结合岗位 ID 和版本核对。",
                "details": lines, "source": source, "token": None}
    if len(candidates) != 1:
        raise HTTPException(status_code=409, detail="岗位名称不唯一，请先在图谱中核实岗位。")
    graph = candidates[0]
    if intent["action"] == "query":
        description, lines = _query_graph(graph, intent["scope"], text)
        return {"kind": "query", "description": description, "details": lines or ["当前没有相关记录。"], "source": source, "token": None, "graph_id": graph.graph_id}
    require_graph_admin_role(user)
    plan: dict[str, Any] = {"action": intent["action"], "graph_id": graph.graph_id, "role_name": graph.role.name, "graph_signature": _signature(graph)}
    if intent["action"] == "add_skill":
        skill = intent["skill_name"]
        if any(skill.casefold() in {item.name.casefold(), *(alias.casefold() for alias in item.aliases)} for item in graph.skills):
            raise HTTPException(status_code=409, detail=f"该岗位图谱已包含技能“{skill}”。")
        plan["skill_name"] = skill
        description = f"为“{graph.role.name}”新增技能“{skill}”和岗位技能关系，生成新草稿。"
        details = ["默认类别：专业领域；关系：可选，要求等级 2，权重 0.5。", "没有提供证据，新增关系将标记为待补证；不会自动发布。"]
    elif intent["action"] == "rollback":
        versions = mutation_service.versions(graph.graph_id)
        target = next((item for item in versions if item.version_meta.content_version == intent["version"]), None)
        if target is None:
            raise HTTPException(status_code=404, detail="该岗位没有找到指定版本。")
        if target.graph_id == graph.graph_id:
            raise HTTPException(status_code=409, detail="目标已是当前最新版本。")
        plan["target_graph_id"] = target.graph_id
        description = f"将“{graph.role.name}”的内容恢复到 v{intent['version']}，生成新草稿。"
        details = [f"当前版本：{graph.graph_id}；目标版本：{target.graph_id}。", "原有版本保留，新的草稿不会自动发布。"]
    elif intent["action"] == "add_responsibility":
        if any(item.name.casefold() == intent["name"].casefold() for item in graph.responsibilities):
            raise HTTPException(status_code=409, detail="该职责已存在。")
        plan.update(name=intent["name"], description_text=intent["description"])
        description = f"为“{graph.role.name}”新增职责“{intent['name']}”。"
        details = [f"职责说明：{intent['description']}", "生成新草稿；未提供证据，需补证并审核。"]
    elif intent["action"] in {"delete_node", "rename_node", "update_node", "update_requirement"}:
        kind = intent.get("node_kind", "skill")
        node = graph.role if kind == "role" else _resolve_node(graph, intent["node_text"], kind)
        plan.update(node_id=node.id, node_kind=kind, node_name=node.name)
        if intent["action"] == "delete_node":
            related = (sum(item.skill_id == node.id for item in graph.requirements) + sum(node.id in (item.from_skill_id, item.to_skill_id) for item in graph.prerequisites) + sum(item.skill_id == node.id for item in graph.responsibility_skills)) if kind == "skill" else sum(item.responsibility_id == node.id for item in graph.responsibility_skills)
            description = f"从“{graph.role.name}”删除{'技能' if kind == 'skill' else '职责'}“{node.name}”。"
            details = [f"将清理 {related} 条相关关系。", "生成新草稿，历史版本保留；证据节点不会被删除。"]
        elif intent["action"] == "rename_node":
            plan["new_name"] = intent["new_name"]
            description = f"将“{node.name}”更名为“{intent['new_name']}”。"
            details = [f"岗位：{graph.role.name}；节点 ID：{node.id}。", "生成新草稿，节点 ID 和历史版本保留。"]
        elif intent["action"] == "update_node":
            plan["changes"] = {intent["field"]: intent["value"]}
            description = f"修改“{node.name}”的{'岗位定义' if kind == 'role' else '职责说明'}。"
            old_value = getattr(node, intent["field"])
            details = [f"原内容：{old_value}", f"新内容：{intent['value']}", "生成新草稿；已有证据不会自动证明新内容，请补充证据。"]
        else:
            requirement = next((item for item in graph.requirements if item.skill_id == node.id), None)
            if requirement is None:
                raise HTTPException(status_code=404, detail="该技能没有岗位要求关系。")
            plan["changes"] = intent["changes"]
            field, new_value = next(iter(intent["changes"].items()))
            label = {"weight": "权重", "required_level": "要求等级", "requirement_type": "要求类型"}[field]
            description = f"调整“{graph.role.name}”的技能“{node.name}”{label}。"
            details = [f"{label}：{getattr(requirement, field)} → {new_value}。", "生成新草稿；现有证据引用保留，需要审核。"]
    else:
        raise HTTPException(status_code=422, detail="不支持的操作。")
    return {"kind": "mutation", "description": description, "details": details, "source": source,
            "token": sign_plan(plan, str(user.id), settings.auth_lookup_secret)}


@router.post("/execute")
def execute_operation(payload: ExecuteRequest, user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    require_graph_admin_role(user)
    try:
        plan = verify_plan(payload.token, str(user.id), settings.auth_lookup_secret)
        latest = mutation_service._load_latest(plan["graph_id"])
        if _signature(latest) != plan.get("graph_signature"):
            raise KnowledgeGraphMutationConflictError("图谱内容已变化，请重新生成操作计划。")
        if plan["action"] == "add_skill":
            result = mutation_service.add_skill(plan["graph_id"], plan["skill_name"], plan.get("category", "domain"))
        elif plan["action"] == "add_responsibility":
            result = mutation_service.add_responsibility(plan["graph_id"], plan["name"], plan["description_text"])
        elif plan["action"] == "delete_node":
            result = mutation_service.delete_node(plan["graph_id"], plan["node_id"])
        elif plan["action"] == "rename_node":
            result = mutation_service.update_node(plan["graph_id"], plan["node_id"], KnowledgeGraphNodeUpdate(name=plan["new_name"]))
        elif plan["action"] == "update_node":
            result = mutation_service.update_node(plan["graph_id"], plan["node_id"], KnowledgeGraphNodeUpdate(**plan["changes"]))
        elif plan["action"] == "update_requirement":
            result = mutation_service.update_requirement(plan["graph_id"], plan["node_id"], plan["changes"])
        elif plan["action"] == "rollback":
            result = mutation_service.rollback(plan["graph_id"], plan["target_graph_id"])
        else:
            raise ValueError("不支持的操作")
        try:
            _refresh_graph_projections(result.graph, result.warnings)
        except Exception:
            result.warnings.append("草稿已保存，但图谱索引刷新失败；请稍后刷新页面。")
        return {"graph_id": result.graph_id, "previous_graph_id": result.previous_graph_id,
                "node_id": getattr(result, "node_id", None), "warnings": result.warnings, "status": "draft"}
    except (ValueError, KeyError, KnowledgeGraphMutationConflictError, KnowledgeGraphMutationNotFoundError, ValidationError, KnowledgeGraphValidationError) as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
