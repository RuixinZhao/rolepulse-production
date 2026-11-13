<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { listKnowledgeGraphs } from '@/api/graph'
import { listReviews } from '@/api/reviews'
import DataState from '@/components/DataState.vue'
import { useAsync } from '@/composables/useAsync'
import type { ReviewItem } from '@/types/domain'
import type { KnowledgeGraphSummary } from '@/types/knowledgeGraph'

const router = useRouter()
const reviews = ref<ReviewItem[]>([])
const graphs = ref<KnowledgeGraphSummary[]>([])
const { status, errorText, run } = useAsync()

const pendingReviews = computed(() => reviews.value.filter((item) => item.status === 'pending'))
const evidenceRequests = computed(() => reviews.value.filter((item) => item.status === 'deferred'))
const draftGraphs = computed(() => graphs.value.filter((item) => item.status === 'draft'))
const publishedGraphs = computed(() => graphs.value.filter((item) => item.status === 'published'))

const metrics = computed(() => [
  { label: '待审核岗位', value: pendingReviews.value.length, hint: '需要给出通过、补证或驳回结论', icon: 'Checked', tone: 'warning' },
  { label: '待补证项目', value: evidenceRequests.value.length, hint: '等待企业补充证据后重新审核', icon: 'Warning', tone: 'danger' },
  { label: '图谱草稿', value: draftGraphs.value.length, hint: '可继续维护节点、关系和岗位定义', icon: 'EditPen', tone: 'primary' },
  { label: '已发布图谱', value: publishedGraphs.value.length, hint: '当前对业务工作台提供的正式版本', icon: 'CircleCheck', tone: 'success' },
])

async function loadWorkspace() {
  await run(async () => {
    const [reviewResult, graphResult] = await Promise.all([
      listReviews(),
      listKnowledgeGraphs(),
    ])
    reviews.value = reviewResult
    graphs.value = graphResult.items
    return { reviews: reviewResult, graphs: graphResult.items }
  })
}

onMounted(loadWorkspace)
</script>

<template>
  <div class="admin-workspace" data-testid="admin-workspace">
    <section class="admin-intro">
      <div>
        <span class="eyebrow">EXPERT GOVERNANCE</span>
        <h2>专家治理台</h2>
        <p>统一处理企业新岗位申请、证据门控和知识图谱版本维护。系统只生成候选，最终发布结论由专家管理员确认。</p>
      </div>
      <div class="intro-actions">
        <el-button type="primary" :icon="'Checked'" data-testid="admin-review-entry" @click="router.push('/reviews')">
          处理新岗位审核
        </el-button>
        <el-button :icon="'Connection'" data-testid="admin-graph-entry" @click="router.push('/graph-governance')">
          维护知识图谱
        </el-button>
      </div>
    </section>

    <DataState :status="status" :error-text="errorText" retryable @retry="loadWorkspace">
      <section class="metric-grid">
        <article v-for="item in metrics" :key="item.label" class="metric-item" :class="`tone-${item.tone}`">
          <el-icon><component :is="item.icon" /></el-icon>
          <div>
            <span>{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
            <small>{{ item.hint }}</small>
          </div>
        </article>
      </section>

      <section class="workspace-columns">
        <div class="workspace-section">
          <div class="section-heading">
            <div>
              <h3>优先审核</h3>
              <p>按证据数量和提交时间排列的新岗位申请。</p>
            </div>
            <el-button text type="primary" @click="router.push('/reviews')">查看全部</el-button>
          </div>
          <el-table :data="pendingReviews.slice(0, 5)" empty-text="当前没有待审核岗位" data-testid="admin-review-table">
            <el-table-column prop="title" label="审核对象" min-width="220" />
            <el-table-column prop="source" label="来源企业" min-width="130" />
            <el-table-column prop="evidence" label="证据" width="72" />
            <el-table-column prop="priority" label="优先级" width="82" />
          </el-table>
        </div>

        <div class="workspace-section">
          <div class="section-heading">
            <div>
              <h3>图谱版本</h3>
              <p>草稿可编辑，发布版本保持只读并可追溯。</p>
            </div>
            <el-button text type="primary" @click="router.push('/graph-governance')">进入治理</el-button>
          </div>
          <div class="graph-list" data-testid="admin-graph-list">
            <button v-for="item in graphs.slice(0, 6)" :key="item.graph_id" type="button" @click="router.push({ path: '/graph-governance', query: { graph: item.graph_id } })">
              <span>
                <strong>{{ item.role_name }}</strong>
                <small>{{ item.graph_id }} · v{{ item.content_version }}</small>
              </span>
              <el-tag :type="item.status === 'published' ? 'success' : 'warning'" size="small">
                {{ item.status === 'published' ? '已发布' : '草稿' }}
              </el-tag>
            </button>
            <el-empty v-if="!graphs.length" description="暂无知识图谱" :image-size="72" />
          </div>
        </div>
      </section>
    </DataState>
  </div>
</template>

<style scoped>
.admin-workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 18px;
  min-width: 0;
}

.admin-intro {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  min-width: 0;
  width: 100%;
  padding: 26px 30px;
  border: 1px solid #dfe8f5;
  border-radius: 10px;
  background:
    linear-gradient(110deg, rgb(0 108 255 / 8%), rgb(0 185 239 / 3%) 58%, transparent),
    #fff;
}

.admin-intro h2 {
  margin: 5px 0 8px;
  color: var(--color-text-primary);
  font-size: 28px;
  letter-spacing: 0;
}

.admin-intro p {
  max-width: 720px;
  margin: 0;
  color: var(--color-text-secondary);
  line-height: 1.7;
  overflow-wrap: anywhere;
}

.intro-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 10px;
}

.metric-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.metric-item {
  display: grid;
  grid-template-columns: 42px 1fr;
  gap: 12px;
  min-height: 128px;
  padding: 18px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: #fff;
}

.metric-item > .el-icon {
  width: 42px;
  height: 42px;
  border-radius: 8px;
  color: var(--color-primary);
  background: #edf5ff;
  font-size: 21px;
}

.metric-item span,
.metric-item small,
.metric-item strong {
  display: block;
}

.metric-item span {
  color: var(--color-text-secondary);
  font-size: 13px;
}

.metric-item strong {
  margin: 4px 0;
  color: var(--color-text-primary);
  font-size: 28px;
}

.metric-item small {
  color: #8491a5;
  line-height: 1.45;
}

.tone-warning > .el-icon { color: #b54708; background: #fff4e5; }
.tone-danger > .el-icon { color: #d92d20; background: #fff0ee; }
.tone-success > .el-icon { color: #067647; background: #ecfdf3; }

.workspace-columns {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(360px, 0.85fr);
  gap: 16px;
  margin-top: 16px;
  min-width: 0;
}

.workspace-section {
  min-width: 0;
  width: 100%;
  padding: 20px;
  border: 1px solid var(--color-border);
  border-radius: 8px;
  background: #fff;
}

.section-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 14px;
}

.section-heading h3,
.section-heading p {
  margin: 0;
}

.section-heading h3 { color: var(--color-text-primary); font-size: 17px; }
.section-heading p { margin-top: 5px; color: var(--color-text-secondary); font-size: 13px; }

.graph-list {
  display: grid;
  gap: 8px;
}

.graph-list button {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  width: 100%;
  padding: 12px 13px;
  border: 1px solid #e5eaf2;
  border-radius: 7px;
  color: inherit;
  background: #fbfcfe;
  text-align: left;
  cursor: pointer;
  transition: border-color 180ms ease, background 180ms ease;
}

.graph-list button:hover { border-color: #9bc5ff; background: #f4f9ff; }
.graph-list strong,
.graph-list small { display: block; }
.graph-list small { margin-top: 4px; color: #8491a5; }

@media (max-width: 1100px) {
  .metric-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .workspace-columns { grid-template-columns: 1fr; }
}

@media (max-width: 760px) {
  .admin-intro { align-items: flex-start; flex-direction: column; padding: 22px; }
  .intro-actions { justify-content: flex-start; }
  .metric-grid { grid-template-columns: 1fr; }
}
</style>
