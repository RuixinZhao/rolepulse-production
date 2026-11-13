import type {
  JobKnowledgeGraph,
  KnowledgeGraphSummary,
} from '@/types/knowledgeGraph'
import governedDataAnnotatorGraph from './data/data_annotator_v1.json'

/**
 * KNOWLEDGE_GRAPH_SCHEMA.md v2.0 的完整示例。
 *
 * Mock 保持规范原始结构；ECharts 所需的 nodes/edges 由展示层另行投影。
 */
export const knowledgeGraphExampleData = {
  schema_version: '2.0',
  graph_id: 'backend_engineer_v1',
  version_meta: {
    content_version: 1,
    based_on: null,
    status: 'published',
    created_at: '2026-07-24',
    effective_from: '2026-07-24',
    change_summary: [],
  },
  role: {
    id: 'role_backend_engineer',
    type: 'role',
    name: '后端工程师',
    definition: '负责服务端应用与 API 的设计、开发和维护，保障系统的功能正确性、性能和稳定性。',
    experience_years_min: 1,
    experience_years_max: 3,
    education_min: 'bachelor',
    industries: ['互联网', '金融科技'],
  },
  responsibilities: [
    {
      id: 'resp_api_development',
      type: 'responsibility',
      name: '设计与实现后端 API',
      description: '负责接口设计、开发、联调和文档维护，保证接口的正确性和可维护性。',
      evidence_ids: ['ev_000001'],
    },
    {
      id: 'resp_service_maintenance',
      type: 'responsibility',
      name: '保障线上服务稳定运行',
      description: '负责服务监控、问题定位和性能优化，处理线上故障。',
      evidence_ids: ['ev_000002'],
    },
  ],
  skills: [
    {
      id: 'skill_python',
      type: 'skill',
      name: 'Python',
      aliases: ['Python3', 'Python 开发'],
      category: 'programming_language',
    },
    {
      id: 'skill_http',
      type: 'skill',
      name: 'HTTP 基础',
      aliases: ['HTTP', 'Web 协议'],
      category: 'foundation',
    },
    {
      id: 'skill_fastapi',
      type: 'skill',
      name: 'FastAPI',
      aliases: [],
      category: 'framework',
    },
  ],
  requirements: [
    {
      id: 'req_backend_engineer_python',
      role_id: 'role_backend_engineer',
      skill_id: 'skill_python',
      required_level: 3,
      requirement_type: 'required',
      weight: 1,
      evidence_ids: ['ev_000001'],
    },
    {
      id: 'req_backend_engineer_http',
      role_id: 'role_backend_engineer',
      skill_id: 'skill_http',
      required_level: 2,
      requirement_type: 'required',
      weight: 0.8,
      evidence_ids: ['ev_000002'],
    },
    {
      id: 'req_backend_engineer_fastapi',
      role_id: 'role_backend_engineer',
      skill_id: 'skill_fastapi',
      required_level: 2,
      requirement_type: 'required',
      weight: 0.85,
      evidence_ids: ['ev_000001'],
    },
  ],
  prerequisites: [
    {
      id: 'pre_python_fastapi',
      from_skill_id: 'skill_python',
      to_skill_id: 'skill_fastapi',
      evidence_ids: [],
    },
    {
      id: 'pre_http_fastapi',
      from_skill_id: 'skill_http',
      to_skill_id: 'skill_fastapi',
      evidence_ids: [],
    },
  ],
  responsibility_skills: [
    {
      id: 'rs_api_development_python',
      responsibility_id: 'resp_api_development',
      skill_id: 'skill_python',
    },
    {
      id: 'rs_api_development_fastapi',
      responsibility_id: 'resp_api_development',
      skill_id: 'skill_fastapi',
    },
    {
      id: 'rs_service_maintenance_http',
      responsibility_id: 'resp_service_maintenance',
      skill_id: 'skill_http',
    },
  ],
  related_roles: [
    {
      id: 'rel_backend_engineer_platform_engineer',
      from_role_id: 'role_backend_engineer',
      to_role_id: 'role_platform_engineer',
      relation_type: 'similar_to',
      similarity: 0.72,
      note: '技能栈高度重叠，可作为职业迁移方向。',
      evidence_ids: [],
    },
  ],
  evidences: [
    {
      id: 'ev_000001',
      source_type: 'jd',
      source_ref: 'jd_2026_001873',
      company: '某云服务企业',
      observed_at: '2026-06-30',
      stance: 'support',
      excerpt: '熟练掌握 Python，具备 FastAPI 或 Flask 项目经验，能独立完成后端接口开发。',
      confidence: 0.9,
    },
    {
      id: 'ev_000002',
      source_type: 'jd',
      source_ref: 'jd_2026_002041',
      company: '某电商平台',
      observed_at: '2026-07-05',
      stance: 'support',
      excerpt: '理解 HTTP 协议与 RESTful 规范，能够定位接口性能问题。',
      confidence: 0.85,
    },
  ],
  emerging_metrics: null,
} satisfies JobKnowledgeGraph

/**
 * 当前页面实际运行的数据。
 *
 * 该 JSON 由后端 governed JD 转换命令生成，并已通过同一套 v2.0 严格校验。
 * 类型断言只跨越 JSON 模块的字面量类型扩宽，不会补写或改造源对象。
 */
export const knowledgeGraphData =
  governedDataAnnotatorGraph as JobKnowledgeGraph

export const knowledgeGraphMockItems: JobKnowledgeGraph[] = [
  knowledgeGraphData,
  knowledgeGraphExampleData,
]

export const knowledgeGraphMockCatalog: KnowledgeGraphSummary[] =
  knowledgeGraphMockItems.map((graph) => ({
    graph_id: graph.graph_id,
    role_id: graph.role.id,
    role_name: graph.role.name,
    status: graph.version_meta.status,
    content_version: graph.version_meta.content_version,
    created_at: graph.version_meta.created_at,
    responsibility_count: graph.responsibilities.length,
    skill_count: graph.skills.length,
    evidence_count: graph.evidences.length,
  }))
