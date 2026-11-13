import { describe, expect, it } from 'vitest'
import { useFileUpload } from '@/composables/useFileUpload'

describe('useFileUpload', () => {
  it('validates file extension and size', () => {
    const upload = useFileUpload<{ id: string }>({
      allowedExtensions: ['.pdf'],
      maxSizeMb: 1,
    })

    const badFile = new File(['x'], 'resume.txt', { type: 'text/plain' })
    expect(upload.setFile(badFile)).toBe(false)
    expect(upload.state.errorText).toContain('文件类型不支持')

    const goodFile = new File([new Uint8Array(128)], 'resume.pdf', { type: 'application/pdf' })
    expect(upload.setFile(goodFile)).toBe(true)
    expect(upload.state.errorText).toBe('')
  })

  it('uploads selected file and stores result', async () => {
    const upload = useFileUpload<{ id: string }>({
      allowedExtensions: ['.pdf'],
      maxSizeMb: 1,
    })

    upload.setFile(new File([new Uint8Array(16)], 'resume.pdf', { type: 'application/pdf' }))
    const result = await upload.upload(async (_file, onProgress) => {
      onProgress(40)
      onProgress(100)
      return { id: 'resume_001' }
    })

    expect(result).toEqual({ id: 'resume_001' })
    expect(upload.state.progress).toBe(100)
    expect(upload.lastResult.value).toEqual({ id: 'resume_001' })
    expect(upload.canUpload.value).toBe(false)
  })

  it('aborts an active upload and resets all upload state', async () => {
    const upload = useFileUpload<{ id: string }>({
      allowedExtensions: ['.pdf'],
      maxSizeMb: 1,
    })
    upload.setFile(new File([new Uint8Array(16)], 'resume.pdf', { type: 'application/pdf' }))

    const pending = upload.upload(async (_file, _onProgress, signal) => {
      await new Promise<void>((resolve, reject) => {
        signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
        window.setTimeout(resolve, 100)
      })
      return { id: 'should-not-complete' }
    })

    upload.cancel()
    upload.reset('上传已取消')
    expect(await pending).toBeNull()
    expect(upload.selectedFile.value).toBeNull()
    expect(upload.lastResult.value).toBeNull()
    expect(upload.state.progress).toBe(0)
    expect(upload.state.errorText).toBe('上传已取消')
  })
})
