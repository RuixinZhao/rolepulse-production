export type JdLibraryStatus = 'active' | 'archived'
export type JdFreshness = 'fresh' | 'aging' | 'stale' | 'expired' | 'unknown' | 'invalid_time'

export interface JdLibraryRecord {
  record_id: string
  source_task_id: string | null
  title: string
  company: string | null
  city: string | null
  edit_version: string
  source_name: string | null
  cleaning_status: string
  published_at: string | null
  crawled_at: string | null
  age_days: number | null
  freshness: JdFreshness
  status: JdLibraryStatus
  reason: string | null
  changed_at: string | null
}

export interface JdLibraryQuery {
  page: number
  page_size: number
  keyword: string
  status: 'all' | JdLibraryStatus
  freshness: 'all' | JdFreshness
}

export interface JdLibraryChange {
  record_ids: string[]
  status: JdLibraryStatus
  reason: string
}

export type JdEditField = 'title' | 'company' | 'city'

export interface JdLibraryEdit {
  changes: Partial<Record<JdEditField, string>>
  edit_version: string
  reason: string
}
