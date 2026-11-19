<script setup lang="ts">
import { providerName } from '@/utils/modelBrand'
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Loading, MagicStick } from '@element-plus/icons-vue'
import { useMatchingStore } from '@/stores/matching'
import { usePathPlanStore } from '@/stores/pathPlan'
import { useResumeStore } from '@/stores/resume'
import { useMock } from '@/api/client'
import type { LearningGuide, LearningGuideTarget, SkillSimulation } from '@/types/domain'

const route = useRoute()
const router = useRouter()
const resumeStore = useResumeStore()
const matchingStore = useMatchingStore()
const pathPlanStore = usePathPlanStore()
const errorText = ref('')
const targetJobName = ref('目标岗位')
const learningGuide = ref<LearningGuide | null>(null)
const guideOpen = ref(false)
const activeGuideSkill = ref<LearningGuideTarget | null>(null)
const guideErrorText = ref('')
const guideElapsedSeconds = ref(0)
let guideTimer: number | undefined
const planConfig = reactive({
  plan_weeks: 8,
  hours_per_week: 8,
  difficulty_preference: 'balanced',
  course_type_preference: 'mixed',
  cost_preference: 'low',
  accept_projects: true,
  plan_goal: 'close_gap' as 'close_gap' | 'interview' | 'career_transition',
  start_date: '',
})

const plan = computed(() => pathPlanStore.plan)
const missingSkills = computed(() => plan.value?.simulations ?? [])
const improvementSkills = computed(() => plan.value?.skill_assessments?.filter(item =>
  item.category === 'partial' || item.category === 'insufficient_evidence') ?? [])
const assessmentLabels = {
  missing: '缺失', partial: '部分满足', matched: '已满足', insufficient_evidence: '证据不足',
}
async function refreshDiagnosis() {
  if (!plan.value) return
  errorText.value = ''
  try {
    await pathPlanStore.refreshDiagnosis()
  } catch (error) {
    errorText.value = error instanceof Error ? error.message : '重新诊断失败'
  }
}
const canGenerate = computed(() => Boolean(resolveResumeId() && resolveJobId()))
const guideStatusText = computed(() => {
  if (guideElapsedSeconds.value < 2) return '正在整理岗位要求、技能前置关系和你的学习约束'
  if (guideElapsedSeconds.value < 8) return '正在由 AI 细化本技能的学习任务与验收标准'
  if (guideElapsedSeconds.value < 60) return '模型仍在生成，已保持本次请求等待结果'
  return '生成时间超过预期，请继续等待；未得到 LLM 结果前不会展示计划'
})

function stopGuideTimer() {
  if (guideTimer) window.clearInterval(guideTimer)
  guideTimer = undefined
}

function learningDependencies(skill: SkillSimulation): string[] {
  const step = plan.value?.steps.find((item) => item.skills.includes(skill.skill))
  return step?.dependencies ?? []
}

function resolveResumeId() {
  return resumeStore.resumeId || matchingStore.resumeId || (useMock ? 'resume_001' : '')
}

function resolveJobId() {
  return String(route.query.jobId || matchingStore.jobId || '')
}

function updateTargetJobName() {
  targetJobName.value = String(route.query.jobName || plan.value?.job_name || '目标岗位')
}

async function generatePlan() {
  const resumeId = resolveResumeId()
  const jobId = resolveJobId()
  if (!resumeId) {
    errorText.value = '请先在简历解析页面上传并确认人才画像'
    return
  }
  if (!jobId) {
    errorText.value = '请先在人岗匹配页面选择目标岗位'
    return
  }

  errorText.value = ''
  try {
    const created = await pathPlanStore.generate({
      resume_id: resumeId,
      job_id: jobId,
      job_version_id: String(route.query.jobVersionId || '') || undefined,
      ...planConfig,
      start_date: planConfig.start_date || undefined,
    })
    targetJobName.value = created.job_name || targetJobName.value
    await router.replace({
      query: { ...route.query, planId: created.plan_id, jobId, jobName: targetJobName.value },
    })
  } catch (error) {
    errorText.value = error instanceof Error ? error.message : '成长路径生成失败'
  }
}

async function openLearningGuide(skill: LearningGuideTarget) {
  errorText.value = ''
  guideErrorText.value = ''
  learningGuide.value = null
  activeGuideSkill.value = skill
  guideOpen.value = true
  guideElapsedSeconds.value = 0
  stopGuideTimer()
  guideTimer = window.setInterval(() => {
    guideElapsedSeconds.value += 1
  }, 1000)
  try {
    learningGuide.value = await pathPlanStore.getLearningGuide(skill)
  } catch (error) {
    guideErrorText.value = error instanceof Error ? error.message : 'LLM 学习建议生成失败'
  } finally {
    stopGuideTimer()
  }
}

async function initializePlan() {
  updateTargetJobName()
  const planId = typeof route.query.planId === 'string' ? route.query.planId : ''
  if (planId) {
    errorText.value = ''
    try {
      const loaded = await pathPlanStore.load(planId)
      targetJobName.value = String(route.query.jobName || loaded.job_name)
    } catch (error) {
      errorText.value = error instanceof Error ? error.message : '成长路径读取失败'
    }
    return
  }
  if (resolveJobId()) await generatePlan()
}

watch(() => route.query.planId, (nextPlanId, previousPlanId) => {
  if (nextPlanId && nextPlanId !== previousPlanId && nextPlanId !== plan.value?.plan_id) void initializePlan()
})

onMounted(() => {
  void initializePlan()
})

onBeforeUnmount(stopGuideTimer)
</script>

<template>
  <div class="page-grid career-page">
    <section class="career-heading">
      <div>
        <span class="section-kicker">CAREER GROWTH PATH</span>
        <h2>{{ targetJobName }}成长路径</h2>
        <p>根据岗位职责、当前匹配结果和每周可投入时间安排练习。</p>
      </div>
    </section>

    <section v-if="errorText" data-testid="career-path-error">
      <el-alert :title="errorText" type="error" show-icon :closable="false">
        <template #default>
          <el-button v-if="canGenerate" size="small" @click="generatePlan">重试</el-button>
        </template>
      </el-alert>
    </section>

    <div v-if="pathPlanStore.loading" class="career-loading" data-testid="career-path-loading">
      <section v-for="index in 2" :key="index" class="panel">
        <el-skeleton :rows="3" animated />
      </section>
    </div>

    <template v-else-if="plan && !errorText">
      <section class="panel" data-testid="career-plan-overview">
        <h2>计划目标与岗位职责</h2>
        <p>{{ plan.plan_weeks }} 周 · 每周 {{ plan.hours_per_week }} 小时 · 当前匹配度 {{ plan.current_score }}% · 完成计划后预计 {{ plan.projected_score }}%</p>
        <details v-if="plan.role_responsibilities?.length" :open="(plan.role_responsibilities?.length ?? 0) <= 4">
          <summary>岗位职责（{{ plan.role_responsibilities?.length ?? 0 }} 项）</summary>
          <ul v-if="plan.role_responsibilities?.length">
          <li v-for="duty in plan.role_responsibilities" :key="duty">{{ duty }}</li>
        </ul>
        </details>
      </section>
      <section v-if="improvementSkills.length" class="panel">
        <h2>已有技能的提升任务</h2>
        <details :open="(improvementSkills.length) <= 4">
          <summary>提升任务（{{ improvementSkills.length }} 项）</summary>
          <p v-for="item in improvementSkills" :key="item.name">
          <strong>{{ item.name }} · {{ assessmentLabels[item.category] }}</strong> ·
          {{ item.category === 'partial' ? '选取一项岗位职责，独立完成练习，记录输入、实现步骤和验证结果。' : '在简历项目中补充使用该技能的具体任务、个人贡献和可验证成果。' }}
          <el-button plain size="small" :loading="pathPlanStore.loadingGuideSkill === item.name"
            @click="openLearningGuide({ skill: item.name, skill_id: item.skill_id })">查看分阶段建议</el-button>
        </p>
        </details>
        <el-button plain @click="router.push({ name: 'resumes', query: { resume: plan.resume_id } })">查看简历证据</el-button>
      </section>
      <section class="panel" data-testid="career-missing-skills">
        <div class="section-heading">
          <span class="section-index">02</span>
          <div>
            <h2>当前未掌握的技能</h2>
            <p>仅来自本次匹配诊断中的“缺失”能力，不含已掌握、部分满足或证据不足项。</p>
          </div>
        </div>
        <div v-if="!missingSkills.length" data-testid="career-path-diagnosis">
          <template v-if="plan.skill_assessments?.length">
            <p>本次评估了 {{ plan.skill_assessments.length }} 项岗位技能。{{ plan.skill_assessments.some(item => item.category === 'missing') ? '缺失技能暂未关联到学习目录。' : '没有技能被判定为缺失。' }}</p>
            <details :open="plan.skill_assessments.length <= 4">
              <summary>逐项诊断（{{ plan.skill_assessments.length }} 项）</summary>
              <p v-for="item in plan.skill_assessments" :key="item.name">{{ item.name }} · {{ assessmentLabels[item.category] }}</p>
            </details>
          </template>
          <p v-else>{{ plan.skill_assessments ? '当前岗位版本没有可评估的技能要求。' : '这份历史计划没有保存逐项诊断，可重新计算查看。' }}</p>
          <el-button v-if="plan.skill_assessments?.some(item => item.category === 'insufficient_evidence')" type="primary" plain
            @click="router.push({ name: 'resumes', query: { resume: plan.resume_id } })">去简历补充证据</el-button>
          <el-button data-testid="refresh-path-diagnosis" @click="refreshDiagnosis">重新计算</el-button>
          <el-button @click="router.push({ name: 'matching' })">返回人岗匹配</el-button>
        </div>
        <details v-else :open="(missingSkills.length) <= 4">
          <summary>待补技能（{{ missingSkills.length }} 项）</summary>
          <div class="skill-list">
          <article v-for="(skill, index) in missingSkills" :key="skill.skill_id || skill.skill" class="skill-item">
            <div class="skill-priority">{{ index + 1 }}</div>
            <div class="skill-copy">
              <strong>{{ skill.skill }}</strong>
              <span>{{ skill.time_cost }} · {{ skill.difficulty }}难度 · 预计匹配度 +{{ skill.delta }}%</span>
            </div>
          </article>
        </div>
        </details>
      </section>

      <section v-if="missingSkills.length" class="panel" data-testid="career-learning-order">
        <div class="section-heading">
          <span class="section-index">03</span>
          <div>
            <h2>推荐学习顺序</h2>
            <p>已综合技能收益、投入成本和前置关系。</p>
          </div>
        </div>
        <details :open="(missingSkills.length) <= 4">
          <summary>学习顺序（{{ missingSkills.length }} 项）</summary>
          <ol class="learning-timeline">
          <li v-for="(skill, index) in missingSkills" :key="`order-${skill.skill_id || skill.skill}`">
            <span class="timeline-order">{{ index + 1 }}</span>
            <div class="timeline-content">
              <div class="timeline-title">
                <strong>{{ skill.skill }}</strong>
                <el-tag size="small" effect="plain">预计 {{ skill.time_cost }}</el-tag>
              </div>
              <p v-if="learningDependencies(skill).length" class="timeline-dependency">
                前置：{{ learningDependencies(skill).join('、') }}
              </p>
              <p v-else class="timeline-hint">
                {{ index === 0 ? '建议作为起步技能优先完成' : '建议在完成前序技能后开始' }}
              </p>
            </div>
            <el-tooltip content="查看学习、实践和验收建议" placement="top">
              <el-button
                aria-label="查看分阶段学习建议"
                circle
                type="primary"
                plain
                :loading="pathPlanStore.loadingGuideSkill === skill.skill"
                :data-testid="`career-learning-guide-${index}`"
                @click="openLearningGuide(skill)"
              >
                <el-icon><MagicStick /></el-icon>
              </el-button>
            </el-tooltip>
          </li>
        </ol>
        </details>
      </section>
      <section v-if="plan.steps.length" class="panel" data-testid="career-practice-plan">
        <h2>分周实践与交付</h2>
        <details :open="(plan.steps.length) <= 4">
          <summary>分周任务（{{ plan.steps.length }} 项）</summary>
          <article v-for="step in plan.steps" :key="step.week + step.goal" class="week-card">
          <div class="skill-copy">
            <strong>{{ step.week }} · {{ step.goal }}</strong>
            <span v-if="step.estimated_hours">预计投入 {{ step.estimated_hours }} 小时</span>
            <p>{{ step.project }}</p>
            <span v-if="step.resource_title && step.resource_type !== 'unavailable'">参考资源 · {{ step.resource_provider }} · {{ step.resource_title }}</span>
          </div>
        </article>
        </details>
      </section>
    </template>

    <section v-else-if="!errorText" class="panel" data-testid="career-path-empty">
      <el-empty description="请选择目标岗位后生成成长路径">
        <el-button type="primary" :disabled="!canGenerate" @click="generatePlan">生成缺失技能清单</el-button>
      </el-empty>
    </section>

    <el-dialog
      v-model="guideOpen"
      :title="learningGuide ? `${learningGuide.skill}学习过程` : 'LLM 学习过程'"
      width="760px"
      class="learning-guide-dialog"
      data-testid="career-learning-guide-dialog"
    >
      <div v-if="pathPlanStore.loadingGuideSkill" data-testid="career-learning-guide-loading">
        <div class="guide-loading-copy" role="status" aria-live="polite">
          <el-icon class="is-loading"><Loading /></el-icon>
          <div>
            <strong>正在生成{{ activeGuideSkill?.skill || '该技能' }}的学习过程</strong>
            <p>{{ guideStatusText }} · 已等待 {{ guideElapsedSeconds }} 秒</p>
          </div>
        </div>
        <div class="guide-generation-steps" aria-hidden="true">
          <span class="is-complete">输入已准备</span><span>AI 生成中</span><span>结果校验</span>
        </div>
        <el-skeleton :rows="7" animated />
      </div>
      <template v-else-if="learningGuide">
        <el-alert
          class="guide-source"
          :title="`AI 学习计划：生成耗时 ${Math.max(1, Math.round((learningGuide.generation_duration_ms || 0) / 1000))} 秒。`"
          description="计划时间、前置关系和学习资料已由系统校验。"
          type="success"
          :closable="false"
          show-icon
          data-testid="career-learning-guide-source"
        />
        <div class="guide-summary" data-testid="career-learning-guide-summary">
          <div>
            <span>总学习时间</span>
            <strong>{{ learningGuide.total_hours }} 小时</strong>
          </div>
          <div>
            <span>最终成果</span>
            <strong>{{ learningGuide.final_deliverables.length }} 项可交付物</strong>
          </div>
        </div>
        <section class="guide-goal">
          <span>学习目标</span>
          <p>{{ learningGuide.learning_goal }}</p>
        </section>
        <section v-if="learningGuide.recommended_courses?.length" class="guide-goal" data-testid="career-learning-guide-courses">
          <span>推荐课程（来自课程库）</span>
          <ul>
            <li v-for="course in learningGuide.recommended_courses" :key="course.course_id">
              <strong>{{ course.title }}</strong> · {{ course.provider }}：{{ course.reason }}
            </li>
          </ul>
        </section>
        <ol class="guide-stages">
          <li v-for="(stage, index) in learningGuide.stages" :key="stage.title" :data-testid="`career-learning-guide-stage-${index}`">
            <div class="guide-stage-heading">
              <span>{{ index + 1 }}</span>
              <div>
                <strong>{{ stage.title }}</strong>
                <small>{{ stage.duration }}</small>
              </div>
            </div>
            <div class="guide-stage-details">
              <section>
                <span>学习内容</span>
                <ul>
                  <li v-for="content in stage.learning_content" :key="content">{{ content }}</li>
                </ul>
              </section>
              <section>
                <span>学习资料</span>
                <div class="guide-resource-list">
                  <el-tag v-for="resource in stage.resources" :key="resource.title" effect="plain">
                    {{ resource.title }} · {{ resource.provider }}
                  </el-tag>
                </div>
              </section>
              <section>
                <span>实践任务</span>
                <p>{{ stage.practice_task }}</p>
              </section>
              <section class="guide-stage-outcome">
                <span>阶段成果</span>
                <ul>
                  <li v-for="deliverable in stage.stage_deliverables" :key="deliverable">{{ deliverable }}</li>
                </ul>
                <span>验收标准</span>
                <ul>
                  <li v-for="criterion in stage.acceptance_criteria" :key="criterion">{{ criterion }}</li>
                </ul>
              </section>
            </div>
          </li>
        </ol>
        <section class="guide-final-deliverables">
          <div>
            <span>完成后你将获得</span>
            <p>这些成果可用于项目展示、简历补充或面试说明。</p>
          </div>
          <div>
            <el-tag v-for="deliverable in learningGuide.final_deliverables" :key="deliverable" type="success" effect="plain">
              {{ deliverable }}
            </el-tag>
          </div>
        </section>
        <p>请结合个人基础调整学习计划。</p>
        <details data-testid="career-generation-info">
          <summary>生成信息</summary>
          <p>{{ learningGuide.provider === 'catalog' ? '课程库' : providerName(learningGuide.provider) }} · {{ learningGuide.model }}</p>
          <p>{{ learningGuide.disclaimer }}</p>
        </details>
      </template>
      <el-result
        v-else-if="guideErrorText"
        icon="error"
        title="学习建议生成失败"
        :sub-title="guideErrorText"
      >
        <template #extra>
          <el-button v-if="activeGuideSkill" type="primary" @click="openLearningGuide(activeGuideSkill)">
            重试生成
          </el-button>
        </template>
      </el-result>
      <el-empty v-else description="暂未生成学习建议" />
    </el-dialog>
  </div>
</template>

<style scoped>
.career-page { gap: 16px; }
.career-heading { display: flex; align-items: center; justify-content: space-between; gap: 20px; padding: 4px 2px 2px; }
.career-heading h2 { margin: 5px 0; font-size: 24px; }
.career-heading p, .section-heading p { margin: 0; color: var(--color-text-secondary); font-size: 13px; }
.section-kicker { color: var(--color-primary); font-size: 11px; font-weight: 750; }
.career-loading { display: grid; gap: 16px; }
.plan-config { display: grid; gap: 12px; }
.plan-config-form { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0 16px; }
.plan-config-form :deep(.el-form-item) { margin-bottom: 8px; }
.plan-config-form :deep(.el-form-item:first-child) { grid-column: span 3; }
.plan-config-form :deep(.el-form-item__label) { padding-bottom: 5px; color: var(--color-text-secondary); font-size: 12px; }
.plan-config-form :deep(.el-select), .plan-config-form :deep(.el-date-editor) { width: 100%; }
.inline-fields { display: grid; width: 100%; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
.plan-config-footer { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding-top: 12px; border-top: 1px solid var(--color-border); color: var(--color-text-secondary); font-size: 13px; }
.section-heading { display: flex; align-items: center; gap: 12px; margin-bottom: 18px; }
.section-heading h2 { margin: 0 0 4px; font-size: 17px; }
.section-index { display: grid; width: 36px; height: 36px; place-items: center; border: 1px solid rgba(0, 108, 255, .25); border-radius: 6px; background: var(--color-primary-soft); color: var(--color-primary); font-size: 12px; font-weight: 800; }
.skill-list { display: grid; gap: 9px; }
.skill-item { display: grid; grid-template-columns: 34px minmax(0, 1fr) auto; align-items: center; gap: 12px; padding: 13px; border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-surface-soft); }
.skill-priority { display: grid; width: 30px; height: 30px; place-items: center; border-radius: 50%; background: var(--color-primary); color: #fff; font-size: 12px; font-weight: 800; }
details > summary { cursor: pointer; padding: 9px 0; font-weight: 600; color: var(--color-primary); }
.week-card { padding: 14px 16px; margin-top: 8px; border: 1px solid var(--color-border); border-radius: 8px; overflow-wrap: anywhere; }
.week-card p { margin: 4px 0; }
.skill-copy { display: grid; gap: 5px; min-width: 0; }
.skill-copy strong { overflow-wrap: anywhere; font-size: 14px; }
.skill-copy span { color: var(--color-text-secondary); font-size: 12px; }
.learning-timeline { display: grid; gap: 0; margin: 0; padding: 0; list-style: none; }
.learning-timeline li { position: relative; display: grid; grid-template-columns: 32px minmax(0, 1fr) 32px; align-items: start; gap: 12px; min-height: 74px; padding-bottom: 16px; }
.learning-timeline li::after { position: absolute; top: 32px; bottom: 0; left: 15px; width: 1px; background: #cdddf6; content: ''; }
.learning-timeline li:last-child { min-height: 58px; padding-bottom: 0; }
.learning-timeline li:last-child::after { display: none; }
.timeline-order { position: relative; z-index: 1; display: grid; width: 31px; height: 31px; place-items: center; border: 1px solid #bfd6ff; border-radius: 50%; background: #fff; color: var(--color-primary); font-size: 12px; font-weight: 800; }
.learning-timeline li:first-child .timeline-order { border-color: var(--color-primary); background: var(--color-primary); color: #fff; }
.timeline-content { display: grid; gap: 5px; min-width: 0; padding-top: 3px; }
.timeline-title { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.timeline-title strong { overflow-wrap: anywhere; color: var(--color-text-primary); font-size: 15px; line-height: 1.4; }
.timeline-dependency, .timeline-hint { margin: 0; color: var(--color-text-secondary); font-size: 12px; line-height: 1.45; }
.timeline-dependency { color: #46617f; }
.guide-loading-copy { display: flex; align-items: flex-start; gap: 10px; margin-bottom: 14px; color: var(--color-primary); }
.guide-loading-copy .el-icon { margin-top: 2px; font-size: 18px; }
.guide-loading-copy strong { display: block; color: var(--color-text-primary); font-size: 14px; }
.guide-loading-copy p { margin: 5px 0 0; color: var(--color-text-secondary); font-size: 12px; line-height: 1.5; }
.guide-generation-steps { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 16px 28px; color: var(--color-text-secondary); font-size: 12px; }
.guide-generation-steps span { padding: 4px 8px; border: 1px solid var(--color-border); border-radius: 4px; background: var(--color-surface-soft); }
.guide-generation-steps .is-complete { border-color: #a9dfc3; color: var(--color-success); background: #f4fbf7; }
.guide-source { margin-bottom: 14px; }
.guide-summary { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin-bottom: 16px; }
.guide-summary > div { display: grid; gap: 4px; padding: 12px; border: 1px solid var(--color-border); border-radius: 8px; background: var(--color-surface-soft); }
.guide-summary span, .guide-goal > span, .guide-stage-details section > span, .guide-final-deliverables span { color: var(--color-text-secondary); font-size: 12px; }
.guide-summary strong { color: var(--color-text-primary); font-size: 16px; }
.guide-goal { padding: 0 0 17px; border-bottom: 1px solid var(--color-border); }
.guide-goal p { margin: 5px 0 0; color: var(--color-text-primary); font-size: 14px; line-height: 1.65; }
.guide-stages { display: grid; gap: 0; margin: 0; padding: 18px 0 0; list-style: none; }
.guide-stages > li { position: relative; display: grid; grid-template-columns: 34px minmax(0, 1fr); gap: 12px; padding: 0 0 20px; }
.guide-stages > li::after { position: absolute; top: 33px; bottom: 0; left: 16px; width: 1px; background: #cdddf6; content: ''; }
.guide-stages > li:last-child { padding-bottom: 6px; }
.guide-stages > li:last-child::after { display: none; }
.guide-stage-heading { display: contents; }
.guide-stage-heading > span { z-index: 1; display: grid; width: 32px; height: 32px; place-items: center; border-radius: 50%; background: var(--color-primary); color: #fff; font-size: 12px; font-weight: 800; }
.guide-stage-heading strong { display: block; color: var(--color-text-primary); font-size: 15px; line-height: 1.35; }
.guide-stage-heading small { display: block; margin-top: 3px; color: var(--color-primary); font-size: 12px; }
.guide-stage-details { display: grid; grid-column: 2; gap: 12px; padding-top: 3px; }
.guide-stage-details section { display: grid; gap: 5px; }
.guide-stage-details p { margin: 0; color: var(--color-text-primary); font-size: 13px; line-height: 1.6; }
.guide-stage-details ul { display: grid; gap: 4px; margin: 0; padding-left: 18px; color: var(--color-text-primary); font-size: 13px; line-height: 1.55; }
.guide-resource-list { display: flex; flex-wrap: wrap; gap: 6px; }
.guide-stage-outcome { grid-template-columns: 1fr; padding: 10px; border-left: 2px solid #b9e8d0; background: #f4fbf7; }
.guide-final-deliverables { display: grid; gap: 10px; margin: 10px 0 16px; padding: 14px; border: 1px solid #cfe9dc; border-radius: 8px; background: #f4fbf7; }
.guide-final-deliverables p { margin: 4px 0 0; color: var(--color-text-secondary); font-size: 12px; line-height: 1.5; }
.guide-final-deliverables > div:last-child { display: flex; flex-wrap: wrap; gap: 7px; }
@media (max-width: 760px) { .career-heading { align-items: flex-start; flex-direction: column; } .plan-config-form { grid-template-columns: 1fr; } .plan-config-form :deep(.el-form-item:first-child) { grid-column: auto; } .inline-fields { grid-template-columns: 1fr; } .plan-config-footer { align-items: flex-start; flex-direction: column; } .skill-item { grid-template-columns: 34px minmax(0, 1fr); } .learning-timeline li { grid-template-columns: 32px minmax(0, 1fr) 32px; gap: 10px; } .timeline-title { align-items: flex-start; flex-direction: column; gap: 5px; } .guide-summary { grid-template-columns: 1fr; } }
</style>
