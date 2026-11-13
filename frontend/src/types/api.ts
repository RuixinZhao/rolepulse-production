export interface ApiResponse<T> {
  code: number
  message: string
  data: T
  request_id: string
  timestamp: string
}

export interface PageResult<T> {
  items: T[]
  page: number
  page_size: number
  total: number
  total_pages: number
}

export type AsyncStatus = 'idle' | 'loading' | 'success' | 'empty' | 'error'
