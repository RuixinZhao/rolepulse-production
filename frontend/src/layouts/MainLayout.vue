<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMock } from '@/api/client'
import BackgroundTasks from '@/components/BackgroundTasks.vue'
import BrandMark from '@/components/BrandMark.vue'
import SparkSupportMark from '@/components/SparkSupportMark.vue'
import { providerName } from '@/utils/modelBrand'
import { dataCenterTitle } from '@/views/data-provenance/copy'
import { useAppStore, type UserRole } from '@/stores/app'
import { useMatchingStore } from '@/stores/matching'
import { useResumeStore } from '@/stores/resume'

interface NavItem {
  title: string
  path: string
  icon: string
  group: string
  roles: UserRole[]
}

const route = useRoute()
const router = useRouter()
const appStore = useAppStore()
const matchingStore = useMatchingStore()
const resumeStore = useResumeStore()

let healthTimer: ReturnType<typeof setInterval> | undefined
function refreshHealth() {
  if (document.visibilityState !== 'hidden') void appStore.checkServiceHealth()
}
onMounted(() => {
  void appStore.checkServiceHealth()
  healthTimer = setInterval(refreshHealth, 15000)
  window.addEventListener('focus', refreshHealth)
  document.addEventListener('visibilitychange', refreshHealth)
})
onBeforeUnmount(() => {
  if (healthTimer) clearInterval(healthTimer)
  window.removeEventListener('focus', refreshHealth)
  document.removeEventListener('visibilitychange', refreshHealth)
})

const navItems: NavItem[] = [
  { title: '人才库', path: '/talent-pool', icon: 'User', group: '业务总览', roles: ['enterprise_admin', 'admin'] },
  { title: '系统总览', path: '/dashboard', icon: 'DataBoard', group: '业务总览', roles: ['enterprise_admin', 'admin'] },
  { title: '专家治理台', path: '/admin', icon: 'Management', group: '业务总览', roles: ['admin'] },
  { title: '企业人才工作台', path: '/enterprise', icon: 'OfficeBuilding', group: '业务总览', roles: ['enterprise_admin'] },
  { title: '新增岗位申请', path: '/role-applications', icon: 'CirclePlus', group: '岗位洞察', roles: ['enterprise_admin'] },
  { title: '新岗位雷达', path: '/emerging-roles', icon: 'TrendCharts', group: '岗位洞察', roles: ['enterprise_admin', 'admin'] },
  { title: '岗位能力演化', path: '/evolution', icon: 'Histogram', group: '岗位洞察', roles: ['enterprise_admin', 'admin'] },
  { title: '全景能力图谱', path: '/graph', icon: 'Share', group: '岗位洞察', roles: ['candidate', 'enterprise_admin', 'admin'] },
  { title: '图谱 Agent', path: '/graph-agent', icon: 'Connection', group: '岗位洞察', roles: ['enterprise_admin', 'admin'] },
  { title: dataCenterTitle, path: '/data', icon: 'Coin', group: '数据治理', roles: ['enterprise_admin', 'admin'] },
  { title: '技能权重动态更新中心', path: '/skill-weights', icon: 'Operation', group: '数据治理', roles: ['admin'] },
  { title: '图谱治理', path: '/graph-governance', icon: 'Stamp', group: '数据治理', roles: ['admin'] },
  { title: '简历解析', path: '/resumes', icon: 'Document', group: '人才诊断', roles: ['candidate'] },
  { title: '人岗匹配', path: '/matching', icon: 'Aim', group: '人才诊断', roles: ['candidate'] },
  { title: '路径规划', path: '/career-path', icon: 'Guide', group: '人才诊断', roles: ['candidate'] },
  { title: '新岗位审核', path: '/reviews', icon: 'Checked', group: '管理中心', roles: ['admin'] },
]

const allowedNavItems = computed(() => navItems.filter((item) => appStore.activeRole && item.roles.includes(appStore.activeRole)))

const groupedNav = computed(() => {
  const groups = new Map<string, NavItem[]>()
  allowedNavItems.value.forEach((item) => {
    groups.set(item.group, [...(groups.get(item.group) ?? []), item])
  })
  return Array.from(groups.entries())
})

const topRoleLabels: Record<UserRole, string> = {
  candidate: '求职者',
  enterprise_admin: 'HR',
  admin: '专家',
}

const topRoleLabel = computed(() => {
  if (!appStore.activeRole) return '未登录'
  return topRoleLabels[appStore.activeRole]
})

const userInitial = computed(() => topRoleLabel.value.trim().slice(0, 1) || 'R')

function isNavActive(item: NavItem) {
  if (route.path === item.path) return true
  if (item.path === '/talent-pool') return route.name === 'talentCandidate'
  if (item.path === '/data') return route.matched.some((record) => record.name === 'dataWorkspace')
  return route.name === 'jobDetail' && item.path === '/emerging-roles'
}

async function logout() {
  await appStore.logout()
  resumeStore.clearOwnerContext()
  matchingStore.clearResumeContext()
  await router.push('/login')
}

async function switchIdentity() {
  await appStore.logout()
  resumeStore.clearOwnerContext()
  matchingStore.clearResumeContext()
  await router.push({ path: '/login', query: { mode: 'login' } })
}

function graphSearchQuery() {
  const keyword = appStore.globalKeyword.trim()
  return keyword ? { q: keyword } : {}
}

function applyGlobalSearch() {
  const query = graphSearchQuery()
  if (route.name === 'graph') {
    router.replace({ name: 'graph', query })
    return
  }
  if (appStore.globalKeyword.trim()) {
    router.push({ name: 'graph', query })
  }
}

function handleGlobalSearchInput() {
  if (route.name === 'graph') {
    router.replace({ name: 'graph', query: graphSearchQuery() })
  }
}
</script>

<template>
  <el-container class="app-shell">
    <el-aside class="app-aside" width="236px">
      <div class="brand" data-testid="app-brand">
        <BrandMark class="brand-mark" />
        <div class="brand-copy">
          <strong>RolePulse</strong>
          <span>TALENT INTELLIGENCE</span>
        </div>
      </div>
      <el-scrollbar class="nav-scroll">
        <div v-for="[group, items] in groupedNav" :key="group" class="nav-group">
          <p>{{ group }}</p>
          <RouterLink
            v-for="item in items"
            :key="item.path"
            :to="item.path"
            class="nav-link"
            :class="{ active: isNavActive(item) }"
            :data-testid="`nav-${item.path.replace(/\//g, '-')}`"
          >
            <el-icon><component :is="item.icon" /></el-icon>
            <span>{{ item.title }}</span>
          </RouterLink>
        </div>
      </el-scrollbar>
      <div class="sidebar-status" data-testid="sidebar-status">
        <strong><span v-if="appStore.serviceHealthy" class="online-dot" />{{ appStore.serviceModeLabel }}</strong>
        <small>{{ appStore.roleLabel }} · {{ useMock ? '演示数据模式' : '真实服务模式' }}</small>
      </div>
    </el-aside>

    <el-container>
      <el-header class="topbar">
        <div class="topbar-heading">
          <div class="model-support-line" data-testid="model-support-line">
            <SparkSupportMark />
            <span v-if="appStore.activeModelProvider !== 'unknown'" class="runtime-provider">
              通用 AI 服务 · {{ providerName(appStore.activeModelProvider) }}
            </span>
          </div>
          <h1>{{ route.meta.title }}</h1>
        </div>
        <div class="topbar-actions">
          <BackgroundTasks />
          <div data-testid="global-search">
            <el-input
              v-model="appStore.globalKeyword"
              placeholder="搜索岗位、技能、证据"
              :prefix-icon="'Search'"
              clearable
              @input="handleGlobalSearchInput"
              @keyup.enter="applyGlobalSearch"
              @clear="handleGlobalSearchInput"
            />
          </div>
          <el-tag class="service-status" :type="appStore.serviceHealthy ? 'success' : 'warning'" effect="light" data-testid="service-status">
            {{ appStore.serviceModeLabel }}
          </el-tag>
          <el-dropdown trigger="click">
            <el-button class="profile-menu" data-testid="role-menu">
              <span class="profile-avatar">{{ userInitial }}</span>
              <span class="profile-copy">
                <strong>{{ topRoleLabel }}</strong>
              </span>
              <el-icon class="el-icon--right"><ArrowDown /></el-icon>
            </el-button>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item disabled class="account-detail-item">
                  <div class="account-detail">
                    <span>账号详情</span>
                    <strong>{{ appStore.authUser?.display_name }}</strong>
                    <small>{{ appStore.authUser?.account }}</small>
                  </div>
                </el-dropdown-item>
                <el-dropdown-item divided @click="switchIdentity">切换身份</el-dropdown-item>
                <el-dropdown-item @click="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </el-header>
      <el-main class="app-main">
        <RouterView />
      </el-main>
    </el-container>
  </el-container>
</template>
