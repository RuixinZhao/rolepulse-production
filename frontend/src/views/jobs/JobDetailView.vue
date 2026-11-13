<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute } from 'vue-router'
import { useRouter } from 'vue-router'
import DataState from '@/components/DataState.vue'
import EvidenceDrawer from '@/components/EvidenceDrawer.vue'
import { getJobDetail } from '@/api/jobs'
import { useAsync } from '@/composables/useAsync'
import type { JobDetail, Skill } from '@/types/domain'

const route = useRoute()
const router = useRouter()
const { status, errorText, run } = useAsync()
const job = ref<JobDetail>()
const drawerVisible = ref(false)
const selectedSkill = ref<Skill>()
const skillDrawerVisible = ref(false)
const skillTypeLabels: Record<Skill['skill_type'], string> = {
  concept: '能力概念',
  skill_point: '技能点',
  tool: '工具',
  framework: '技术框架',
  methodology: '方法论',
}

const mustSkills = computed(() => job.value?.skills.filter((skill) => skill.is_must) ?? [])
const optionalSkills = computed(() => job.value?.skills.filter((skill) => !skill.is_must) ?? [])
const displayTechStacks = computed(() => {
  if (job.value?.tech_stacks?.length) return job.value.tech_stacks
  const stacks = new Map<string, { name: string; coverage: number; required_count: number; missing_count: number; total_count: number; status: 'complete' | 'partial' | 'weak' }>()
  for (const skill of job.value?.skills ?? []) {
    const name = skill.tech_stack || skill.category || '岗位能力'
    const current = stacks.get(name) ?? { name, coverage: 0, required_count: 0, missing_count: 0, total_count: 0, status: 'weak' }
    current.coverage += Math.round(skill.importance * 100)
    current.required_count += skill.is_must ? 1 : 0
    current.total_count += 1
    stacks.set(name, current)
  }
  return Array.from(stacks.values()).map(({ total_count, ...stack }) => {
    const coverage = Math.min(100, Math.round(stack.coverage / Math.max(1, total_count)))
    return {
      ...stack,
      coverage,
      status: coverage >= 85 ? 'complete' : coverage >= 60 ? 'partial' : 'weak',
    }
  })
})

function openSkill(skill: Skill) {
  selectedSkill.value = skill
  skillDrawerVisible.value = true
}

function openStackSkills(stackName: string) {
  const target = job.value?.skills.find((skill) => skill.tech_stack === stackName) ?? job.value?.skills[0]
  if (target) openSkill(target)
}

function runJobAction(action: string) {
  if (!job.value) return
  if (action === '相关岗位查询') {
    void router.push({ name: 'graph', query: { q: job.value.name } })
    ElMessage.success(`已切换到图谱查看 ${job.value.name} 的相关岗位`)
    return
  }
  if (action === '学习资源查询') {
    void router.push({ name: 'careerPath', query: { q: job.value.id } })
    ElMessage.success('已跳转到成长路径查看学习资源')
    return
  }
  ElMessage.success(`${action} 已完成预览`)
}

async function loadJob() {
  job.value = await run(() => getJobDetail(String(route.params.jobId)))
}

onMounted(loadJob)
</script>

<template>
  <DataState :status="status" :error-text="errorText" retryable @retry="loadJob">
    <div v-if="job" class="page-grid">
      <section class="panel">
        <div class="panel-header">
          <div>
            <h1 class="page-title">{{ job.name }}</h1>
            <p class="muted">{{ job.definition }}</p>
          </div>
          <el-button type="primary" @click="drawerVisible = true">查看全部证据</el-button>
        </div>
        <div class="page-grid grid-4">
          <MetricCard :metric="{ label: '置信度', value: Math.round(job.confidence * 100), unit: '%', tone: 'success' }" />
          <MetricCard :metric="{ label: '企业数', value: job.company_count, tone: 'primary' }" />
          <MetricCard :metric="{ label: '有效 JD', value: job.jd_count, tone: 'warning' }" />
          <MetricCard :metric="{ label: '当前版本', value: job.current_version, tone: 'primary' }" />
        </div>
      </section>
      <el-tabs class="panel">
        <el-tab-pane label="岗位画像">
          <el-descriptions :column="2" border>
            <el-descriptions-item label="状态">{{ job.status }}</el-descriptions-item>
            <el-descriptions-item label="阶段">{{ job.stage }}</el-descriptions-item>
            <el-descriptions-item label="首次出现">{{ job.first_seen_at }}</el-descriptions-item>
            <el-descriptions-item label="最近更新">{{ job.updated_at }}</el-descriptions-item>
          </el-descriptions>
          <h3>核心职责</h3>
          <el-check-tag v-for="item in job.responsibilities" :key="item" checked>{{ item }}</el-check-tag>
          <h3>技术栈完整性</h3>
          <div v-if="displayTechStacks.length" class="stack-grid">
            <article v-for="stack in displayTechStacks" :key="stack.name" class="stack-panel">
              <div class="panel-header">
                <div>
                  <strong>{{ stack.name }}</strong>
                  <p class="muted">必备 {{ stack.required_count }} 项 · 缺口 {{ stack.missing_count }} 项</p>
                </div>
                <el-tag :type="stack.status === 'complete' ? 'success' : stack.status === 'weak' ? 'danger' : 'warning'">
                  {{ stack.status }}
                </el-tag>
              </div>
              <el-progress :percentage="stack.coverage" />
              <el-button text type="primary" :data-testid="`expand-stack-${stack.name}`" @click="openStackSkills(stack.name)">展开技能点</el-button>
            </article>
          </div>
          <el-empty v-else description="当前岗位暂未归纳出技术栈聚合" />
        </el-tab-pane>
        <el-tab-pane label="技能结构">
          <div class="skill-toolbar">
            <el-button-group>
              <el-button @click="runJobAction('技能词典对齐')">词典对齐</el-button>
              <el-button @click="runJobAction('技能别名合并')">别名合并</el-button>
              <el-button @click="runJobAction('前置技能路径')">前置路径</el-button>
              <el-button @click="drawerVisible = true">查看证据</el-button>
            </el-button-group>
            <span class="muted">必备 {{ mustSkills.length }} 项 · 加分 {{ optionalSkills.length }} 项</span>
          </div>
          <el-table :data="job.skills">
            <el-table-column prop="name" label="技能" />
            <el-table-column prop="tech_stack" label="技术栈" />
            <el-table-column label="类型" width="110">
              <template #default="{ row }">{{ skillTypeLabels[row.skill_type as Skill['skill_type']] }}</template>
            </el-table-column>
            <el-table-column label="必备" width="80">
              <template #default="{ row }">{{ row.is_must ? '是' : '否' }}</template>
            </el-table-column>
            <el-table-column label="重要度">
              <template #default="{ row }"><el-progress :percentage="Math.round(row.importance * 100)" /></template>
            </el-table-column>
            <el-table-column prop="evidence_count" label="证据" width="80" />
            <el-table-column label="操作" width="180">
              <template #default="{ row }">
                <el-button text type="primary" @click="openSkill(row)">技能详情</el-button>
                <el-button text @click="drawerVisible = true">证据</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
        <el-tab-pane label="技能本体">
          <div class="ontology-list">
            <article v-for="skill in job.skills" :key="skill.id" class="ontology-card">
              <div class="ontology-title">
                <strong>{{ skill.parent_skill ?? skill.category }}</strong>
                <span>→</span>
                <strong class="primary">{{ skill.name }}</strong>
              </div>
              <p class="muted">技术栈：{{ skill.tech_stack }} · 类型：{{ skillTypeLabels[skill.skill_type] }}</p>
              <div class="tag-row">
                <el-tag v-for="item in skill.prerequisites" :key="item" type="info">{{ item }}</el-tag>
                <el-tag v-for="item in skill.related_tools" :key="item" type="success">{{ item }}</el-tag>
              </div>
            </article>
          </div>
        </el-tab-pane>
        <el-tab-pane label="岗位版本">
          <el-timeline>
            <el-timeline-item timestamp="2026-07">v2026.07 新增 VLA 数据闭环与仿真数据清洗。</el-timeline-item>
            <el-timeline-item timestamp="2026-04">v2026.04 ROS2 从加分项升为必备项。</el-timeline-item>
            <el-timeline-item timestamp="2026-01">首次形成岗位候选。</el-timeline-item>
          </el-timeline>
        </el-tab-pane>
      </el-tabs>
      <EvidenceDrawer v-model="drawerVisible" :evidences="job.evidences" />
      <el-drawer v-model="skillDrawerVisible" title="技能点详情" size="420px">
        <template v-if="selectedSkill">
          <el-descriptions :column="1" border>
            <el-descriptions-item label="标准技能">{{ selectedSkill.name }}</el-descriptions-item>
            <el-descriptions-item label="技能类型">{{ skillTypeLabels[selectedSkill.skill_type] }}</el-descriptions-item>
            <el-descriptions-item label="所属技术栈">{{ selectedSkill.tech_stack }}</el-descriptions-item>
            <el-descriptions-item label="上位能力">{{ selectedSkill.parent_skill ?? selectedSkill.category }}</el-descriptions-item>
            <el-descriptions-item label="置信度">{{ Math.round(selectedSkill.confidence * 100) }}%</el-descriptions-item>
          </el-descriptions>
          <h3>前置技能</h3>
          <div class="tag-row">
            <el-tag v-for="item in selectedSkill.prerequisites" :key="item">{{ item }}</el-tag>
          </div>
          <h3>相关工具 / 框架</h3>
          <div class="tag-row">
            <el-tag v-for="item in selectedSkill.related_tools" :key="item" type="success">{{ item }}</el-tag>
          </div>
          <el-button-group class="drawer-actions">
            <el-button type="primary" @click="drawerVisible = true">查看证据</el-button>
            <el-button @click="runJobAction('相关岗位查询')">相关岗位</el-button>
            <el-button @click="runJobAction('学习资源查询')">学习资源</el-button>
          </el-button-group>
        </template>
      </el-drawer>
    </div>
  </DataState>
</template>

<script lang="ts">
import MetricCard from '@/components/MetricCard.vue'
</script>

<style scoped>
.stack-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 12px;
}

.stack-panel,
.ontology-card {
  border: 1px solid var(--color-border);
  border-radius: 8px;
  padding: 14px;
  background: #f8fafc;
}

.skill-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}

.ontology-list {
  display: grid;
  gap: 12px;
}

.ontology-title {
  display: flex;
  align-items: center;
  gap: 8px;
}

.tag-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.drawer-actions {
  margin-top: 18px;
}
</style>
