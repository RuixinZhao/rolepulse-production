import { computed, reactive, ref } from 'vue'
import type { ComputedRef, Ref } from 'vue'
import type { FileUploadState } from '@/types/domain'

export interface FileUploadOptions {
  allowedExtensions: string[]
  allowedMimeTypes?: string[]
  maxSizeMb: number
}

export type FileUploader<TResult> = (
  file: File,
  onProgress: (progress: number) => void,
  signal: AbortSignal,
) => Promise<TResult>

export interface UseFileUploadResult<TResult> {
  selectedFile: Ref<File | null>
  lastResult: Ref<TResult | null>
  state: FileUploadState
  canUpload: ComputedRef<boolean>
  setFile: (file: File) => boolean
  upload: (uploader: FileUploader<TResult>) => Promise<TResult | null>
  cancel: () => void
  reset: (message?: string) => void
  retry: () => Promise<TResult | null>
  validate: (file: File) => string
}

function getExtension(file: File) {
  const parts = file.name.toLowerCase().split('.')
  return parts.length > 1 ? `.${parts.at(-1)}` : ''
}

export function useFileUpload<TResult>(options: FileUploadOptions): UseFileUploadResult<TResult> {
  const selectedFile = ref<File | null>(null)
  const lastResult = ref(null) as Ref<TResult | null>
  const state = reactive<FileUploadState>({
    progress: 0,
    uploading: false,
    cancelling: false,
    errorText: '',
  })
  let abortController: AbortController | null = null
  let lastUploader: FileUploader<TResult> | null = null

  const canUpload = computed<boolean>(
    () => selectedFile.value !== null && !state.uploading && lastResult.value === null,
  )

  function validate(file: File): string {
    const extension = getExtension(file)
    const extensionAllowed = options.allowedExtensions.map((item) => item.toLowerCase()).includes(extension)
    const mimeAllowed = Boolean(options.allowedMimeTypes?.length && options.allowedMimeTypes.includes(file.type))
    if (!extensionAllowed && !mimeAllowed) {
      return `文件类型不支持，请上传 ${options.allowedExtensions.join(' / ')}`
    }
    if (file.size > options.maxSizeMb * 1024 * 1024) {
      return `文件不能超过 ${options.maxSizeMb}MB`
    }
    return ''
  }

  function setFile(file: File) {
    const error = validate(file)
    state.errorText = error
    state.progress = 0
    lastResult.value = null
    selectedFile.value = error ? null : file
    return !error
  }

  async function upload(uploader: FileUploader<TResult>) {
    if (!selectedFile.value) {
      state.errorText = '请先选择文件'
      return null
    }
    lastUploader = uploader
    const controller = new AbortController()
    abortController = controller
    state.uploading = true
    state.cancelling = false
    state.errorText = ''
    state.progress = 0
    try {
      const result = await uploader(selectedFile.value, (progress) => {
        state.progress = Math.min(100, Math.max(0, progress))
      }, controller.signal)
      lastResult.value = result
      state.progress = 100
      return result
    } catch (error) {
      if (controller.signal.aborted) {
        state.errorText = '上传已取消'
      } else {
        state.errorText = error instanceof Error ? error.message : '上传失败'
      }
      return null
    } finally {
      state.uploading = false
      state.cancelling = false
      if (abortController === controller) abortController = null
    }
  }

  function cancel() {
    if (!abortController || !state.uploading) return
    state.cancelling = true
    abortController.abort()
  }

  function reset(message = '') {
    if (state.uploading) cancel()
    selectedFile.value = null
    lastResult.value = null
    lastUploader = null
    state.progress = 0
    state.errorText = message
  }

  async function retry() {
    if (!lastUploader) {
      state.errorText = '没有可重试的上传任务'
      return null
    }
    return upload(lastUploader)
  }

  return {
    selectedFile,
    lastResult,
    state,
    canUpload,
    setFile,
    upload,
    cancel,
    reset,
    retry,
    validate,
  }
}
