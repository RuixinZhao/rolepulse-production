const providerLabels: Readonly<Record<string, string>> = {
  spark: '讯飞星火 Spark',
  iflytek_spark: '讯飞星火 Spark',
  deepseek: 'DeepSeek',
  rules: '本地规则',
  mock: '模拟模式',
  custom: '自定义模型服务',
}

export function providerName(value?: string | null): string {
  return providerLabels[value?.trim().toLowerCase() ?? ''] ?? '当前配置的 AI 服务'
}

// The task service includes its provider before this specific progress message.
export function taskProgressLabel(message?: string | null): string {
  return (message ?? '').replace(/^(?:DeepSeek|星火)(?=正在总结岗位[：:])/u, '')
}
