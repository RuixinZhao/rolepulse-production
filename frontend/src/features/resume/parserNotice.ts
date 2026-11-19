import { providerName } from '@/utils/modelBrand'

export const resumeExtensions = ['.pdf', '.doc', '.docx', '.txt', '.jpg', '.jpeg', '.png', '.webp']
export const resumeFormatHint = '支持 PDF、DOC、DOCX、TXT、JPG/JPEG、PNG、WebP 等格式'

export function resumeParsingNotice(provider?: string | null): string {
  if (provider === 'mock') return '当前为模拟解析，简历不会发送到外部模型。'
  if (provider === 'rules') return '当前由系统规则解析，简历不会发送到外部模型。'
  if (!provider || provider === 'unknown') return '如调用外部模型，将发送已遮蔽可识别联系方式的简历文本。当前服务商信息暂不可用。'
  return `辅助解析时，已遮蔽可识别联系方式的简历文本将发送给 ${providerName(provider)}，按模型用量计费。`
}
