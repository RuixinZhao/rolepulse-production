#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

process.exitCode = await runJsonApiCrawler({
  sourceName: '科大讯飞', sourceDomain: 'iflytek.zhiye.com',
  allowedDomains: ['iflytek.zhiye.com'], defaultReferer: 'https://iflytek.zhiye.com/social/jobs',
  collectionMethod: 'iflytek_official_public_api',
  keywordAliases: {
    '前端': ['Web', '客户端', '软件开发'],
    '后端': ['服务端', 'Java', 'Python', '软件开发'],
    '数据挖掘': ['数据', '算法', '机器学习', '人工智能', '大数据'],
  },
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://iflytek.zhiye.com/api/Jobad/GetJobAdPageList', method: 'POST',
    referer: 'https://iflytek.zhiye.com/social/jobs',
    headers: { 'Content-Type': 'application/json;charset=UTF-8', 'Accept-Language': 'zh-CN' },
    body: { PageIndex: Math.max(0, page - 1), PageSize: pageSize, Category: ['1'], KeyWords: keyword,
      SpecialType: 0, PortalId: '', DisplayFields: ['Category', 'Kind', 'LocId', 'PostDate', 'ClassificationOne', 'ClassificationTwo'] },
  }),
  extractItems: (payload) => payload?.Data || [],
  createSeed: (item) => ({
    detailUrl: `https://iflytek.zhiye.com/social/job/${encodeURIComponent(item.Id)}`,
    jobId: String(item.Id || item.JobAdId || ''), metadata: { title: item.JobAdName, raw_item: item },
    detailText: [`职位名称：${item.JobAdName || ''}`, `工作地点：${(item.LocNames || []).join('、')}`,
      `职位类别：${item.ClassificationOne || item.Category || ''}`, `岗位职责：${item.Duty || ''}`,
      `任职要求：${item.Require || ''}`].join('\n'),
  }),
});
