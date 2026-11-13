import { demoProvenance } from '@/mocks/dataProvenance'
import type { JdEditField, JdLibraryChange, JdLibraryEdit, JdLibraryQuery, JdLibraryRecord } from '@/types/jdLibrary'

const records = new Map<string, JdLibraryRecord>(
  demoProvenance.records.map((record, index) => [
    record.record_id,
    {
      record_id: record.record_id,
      source_task_id: demoProvenance.task_id,
      title: record.normalized_title ?? record.job_title ?? record.record_id,
      company: record.company_name,
      city: record.normalized_city ?? record.city ?? null,
      edit_version: '2026-08-29T07:00:00Z',
      source_name: record.source_name,
      cleaning_status: record.cleaning_status ?? 'unknown',
      published_at: record.published_at,
      crawled_at: record.crawled_at,
      age_days: index === 0 ? 400 : 10,
      freshness: index === 0 ? 'expired' : 'fresh',
      status: 'active',
      reason: null,
      changed_at: null,
    },
  ]),
)

export function mockJdLibrary(query: JdLibraryQuery) {
  const keyword = query.keyword.trim().toLowerCase()
  const filtered = [...records.values()].filter((record) =>
    (query.status === 'all' || query.status === record.status)
    && (query.freshness === 'all' || query.freshness === record.freshness)
    && [record.record_id, record.title, record.company, record.city, record.source_name]
      .join(' ').toLowerCase().includes(keyword),
  )
  const offset = (query.page - 1) * query.page_size
  return {
    items: filtered.slice(offset, offset + query.page_size),
    total: filtered.length,
    page: query.page,
    page_size: query.page_size,
    total_pages: Math.ceil(filtered.length / query.page_size),
  }
}

export function mockJdLibraryChange(change: JdLibraryChange) {
  const selected = [...new Set(change.record_ids)].map((id) => records.get(id))
  if (selected.some((record) => !record)) throw new Error('部分入库 JD 已不存在，请刷新清单')
  let changedCount = 0
  for (const record of selected) {
    if (!record || record.status === change.status) continue
    records.set(record.record_id, {
      ...record,
      status: change.status,
      reason: change.reason,
      changed_at: new Date().toISOString(),
    })
    changedCount += 1
  }
  return { changed_count: changedCount, status: change.status }
}

export function mockJdLibraryEdit(id: string, edit: JdLibraryEdit) {
  const record = records.get(id)
  if (!record) throw new Error('入库 JD 已不存在，请刷新清单')
  const fields = Object.keys(edit.changes) as JdEditField[]
  const changed = fields.some((field) => edit.changes[field] !== record[field])
  if (!changed) return { changed }
  if (record.edit_version !== edit.edit_version) throw new Error('这条 JD 已更新，请重新读取后再编辑')
  records.set(id, { ...record, ...edit.changes, edit_version: new Date().toISOString() })
  return { changed }
}
