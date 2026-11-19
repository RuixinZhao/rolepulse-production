import { defineStore } from 'pinia'
import { apiGet, useMock } from '@/api/client'
import {
  getCurrentUser,
  loginAccount,
  logoutAccount,
  registerAccount,
  type AuthUser,
  type BackendRole,
  type LoginPayload,
  type RegisterPayload,
} from '@/api/auth'

export type UserRole = 'candidate' | 'enterprise_admin' | 'admin'
export type AuthStatus = 'idle' | 'loading' | 'authenticated' | 'anonymous' | 'error'

export interface RoleProfile {
  role: UserRole
  label: string
  subtitle: string
  homePath: string
}

export const roleProfiles: RoleProfile[] = [
  {
    role: 'candidate',
    label: '普通求职者',
    subtitle: '简历解析、人岗匹配、能力差距和成长路径',
    homePath: '/resumes',
  },
  {
    role: 'enterprise_admin',
    label: '企业 HR',
    subtitle: '岗位洞察、企业数据、候选人诊断和岗位报告',
    homePath: '/talent-pool',
  },
  {
    role: 'admin',
    label: '专家管理员',
    subtitle: '岗位审核、图谱治理、版本发布和系统管理',
    homePath: '/admin',
  },
]

function toFrontendRole(role: BackendRole | undefined): UserRole | null {
  if (role === 'ROLE_USER') return 'candidate'
  if (role === 'ROLE_HR') return 'enterprise_admin'
  if (role === 'ROLE_ADMIN') return 'admin'
  return null
}

export const useAppStore = defineStore('app', {
  state: () => ({
    globalKeyword: '',
    serviceHealthy: useMock,
    serviceChecked: useMock,
    healthCheckInFlight: false,
    activeModelProvider: useMock ? 'mock' : 'unknown',
    resumeModelProvider: useMock ? 'mock' : 'unknown',
    authUser: null as AuthUser | null,
    authStatus: 'idle' as AuthStatus,
    sessionChecked: false,
    authError: '',
  }),
  getters: {
    activeRole: (state): UserRole | null => toFrontendRole(state.authUser?.role),
    isAuthenticated: (state) => state.authUser !== null,
    activeProfile(): RoleProfile | null {
      return roleProfiles.find((profile) => profile.role === this.activeRole) ?? null
    },
    roleLabel(): string {
      return this.activeProfile?.label ?? '未登录'
    },
    homePath(): string {
      return this.activeProfile?.homePath ?? '/login'
    },
    serviceModeLabel(state): string {
      if (!state.serviceChecked) return '正在检查后端'
      if (useMock) {
        return state.serviceHealthy ? 'Mock 服务正常' : 'Mock 服务异常'
      }
      return state.serviceHealthy ? '真实后端正常' : '后端连接异常'
    },
  },
  actions: {
    async checkServiceHealth() {
      if (useMock) {
        this.serviceHealthy = true
        this.serviceChecked = true
        return
      }
      if (this.healthCheckInFlight) return
      this.healthCheckInFlight = true
      try {
        const health = await apiGet<{ active_model_provider?: string; resume_model_provider?: string }>('/health')
        this.activeModelProvider = health?.active_model_provider ?? 'unknown'
        this.resumeModelProvider = health?.resume_model_provider ?? 'unknown'
        this.serviceHealthy = true
      } catch {
        this.activeModelProvider = 'unknown'
        this.resumeModelProvider = 'unknown'
        this.serviceHealthy = false
      } finally {
        this.serviceChecked = true
        this.healthCheckInFlight = false
      }
    },
    async authenticate(payload: LoginPayload) {
      this.authStatus = 'loading'
      this.authError = ''
      try {
        const result = await loginAccount(payload)
        this.authUser = result.user
        this.authStatus = 'authenticated'
        this.sessionChecked = true
        return result.user
      } catch (error) {
        this.authStatus = 'error'
        this.authError = error instanceof Error ? error.message : '登录失败，请稍后重试'
        throw error
      }
    },
    async register(payload: RegisterPayload) {
      this.authStatus = 'loading'
      this.authError = ''
      try {
        const result = await registerAccount(payload)
        this.authUser = result.user
        this.authStatus = 'authenticated'
        this.sessionChecked = true
        return result.user
      } catch (error) {
        this.authStatus = 'error'
        this.authError = error instanceof Error ? error.message : '注册失败，请稍后重试'
        throw error
      }
    },
    async restoreSession() {
      if (this.sessionChecked) return this.authUser
      this.authStatus = 'loading'
      const user = await getCurrentUser()
      this.authUser = user
      this.authStatus = user ? 'authenticated' : 'anonymous'
      this.sessionChecked = true
      return user
    },
    async logout() {
      try {
        await logoutAccount()
      } finally {
        this.authUser = null
        this.authStatus = 'anonymous'
        this.sessionChecked = true
        this.authError = ''
      }
    },
    clearAuthError() {
      this.authError = ''
      if (this.authStatus === 'error') this.authStatus = 'anonymous'
    },
  },
})
