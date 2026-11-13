import { apiGet, apiPatch, mockOrRequest } from '@/api/client'
import { mockJdLibrary, mockJdLibraryChange, mockJdLibraryEdit } from '@/mocks/jdLibrary'
import type { PageResult } from '@/types/api'
import type { JdLibraryChange, JdLibraryEdit, JdLibraryQuery, JdLibraryRecord, JdLibraryStatus } from '@/types/jdLibrary'

export function listLibraryJds(query: JdLibraryQuery, signal: AbortSignal) {
  return mockOrRequest<PageResult<JdLibraryRecord>>(
    () => mockJdLibrary(query),
    () => apiGet('/data-provenance/jds', { params: query, signal }),
  )
}

export function changeLibraryJdStatus(change: JdLibraryChange) {
  return mockOrRequest<{ changed_count: number; status: JdLibraryStatus }>(
    () => mockJdLibraryChange(change),
    () => apiPatch('/data-provenance/jds/status', change),
  )
}

export function editLibraryJd(recordId: string, edit: JdLibraryEdit) {
  return mockOrRequest<{ changed: boolean }>(
    () => mockJdLibraryEdit(recordId, edit),
    () => apiPatch(`/data-provenance/jds/${encodeURIComponent(recordId)}`, edit),
  )
}
