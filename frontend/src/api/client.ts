import axios, { type AxiosInstance, type AxiosRequestConfig } from 'axios'
import type { ApiResponse } from '@/types/api'

export const useMock = import.meta.env.VITE_USE_MOCK !== 'false'

export const http: AxiosInstance = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  timeout: 60000,
  withCredentials: true,
})

function isApiResponse<T>(value: unknown): value is ApiResponse<T> {
  if (!value || typeof value !== 'object') return false
  const record = value as Record<string, unknown>
  return 'code' in record && 'message' in record && 'data' in record
}

export function unwrapApiResponse<T>(payload: unknown): T {
  if (isApiResponse<T>(payload)) {
    if (payload.code >= 400) {
      throw new Error(payload.message || '接口请求失败')
    }
    return payload.data
  }
  return payload as T
}

export function normalizeApiError(error: unknown): Error {
  if (axios.isAxiosError(error)) {
    const data = error.response?.data
    if (data && typeof data === 'object' && 'detail' in data) {
      const detail = (data as { detail?: unknown }).detail
      if (typeof detail === 'string' && detail.trim()) {
        return new Error(detail)
      }
      if (isApiResponse<unknown>(detail)) {
        return new Error(`[${detail.code}] ${detail.message || error.message}`)
      }
      if (detail && typeof detail === 'object' && 'message' in detail) {
        const message = (detail as { message?: unknown }).message
        return new Error(typeof message === 'string' ? message : error.message)
      }
      if (Array.isArray(detail)) {
        const message = detail
          .map((item) => {
            if (!item || typeof item !== 'object') return ''
            const record = item as Record<string, unknown>
            const loc = Array.isArray(record.loc) ? record.loc.join('.') : ''
            const msg = typeof record.msg === 'string' ? record.msg : ''
            return [loc, msg].filter(Boolean).join(': ')
          })
          .filter(Boolean)
          .join('; ')
        if (message) return new Error(message)
      }
    }
    if (isApiResponse<unknown>(data)) {
      return new Error(`[${data.code}] ${data.message || error.message}`)
    }
    if (data && typeof data === 'object' && 'message' in data) {
      const message = (data as { message?: unknown }).message
      return new Error(typeof message === 'string' ? message : error.message)
    }
    return new Error(error.message || '网络请求失败')
  }
  return error instanceof Error ? error : new Error('未知错误')
}

export async function request<T>(config: AxiosRequestConfig): Promise<T> {
  try {
    const response = await http.request<unknown>(config)
    return unwrapApiResponse<T>(response.data)
  } catch (error) {
    throw normalizeApiError(error)
  }
}

export function apiGet<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  return request<T>({ ...config, method: 'GET', url })
}

export function apiPost<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
  return request<T>({ ...config, method: 'POST', url, data })
}

export function apiPatch<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
  return request<T>({ ...config, method: 'PATCH', url, data })
}

export function apiPut<T>(url: string, data?: unknown, config?: AxiosRequestConfig): Promise<T> {
  return request<T>({ ...config, method: 'PUT', url, data })
}

export function apiDelete<T>(url: string, config?: AxiosRequestConfig): Promise<T> {
  return request<T>({ ...config, method: 'DELETE', url })
}

export async function mockOrRequest<T>(mockLoader: () => Promise<T> | T, requestLoader: () => Promise<T>): Promise<T> {
  return useMock ? await mockLoader() : await requestLoader()
}

export const wait = (ms = 180) => new Promise((resolve) => window.setTimeout(resolve, ms))
