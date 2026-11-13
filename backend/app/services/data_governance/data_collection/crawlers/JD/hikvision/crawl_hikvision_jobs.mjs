#!/usr/bin/env node
import { runBrowserJsonApiCrawler } from '../common/providers/index.mjs';

process.exitCode = await runBrowserJsonApiCrawler({
  sourceName: '海康威视', sourceDomain: 'talent.hikvision.com',
  allowedDomains: ['talent.hikvision.com'], defaultReferer: 'https://talent.hikvision.com/society/index',
  collectionMethod: 'hikvision_official_public_api', browserWaitMs: 18000,
  keywordAliases: {
    '前端': ['Web', '客户端', '软件开发'],
    '后端': ['服务端', 'Java', 'C++', '软件开发'],
    '数据挖掘': ['数据', '算法', '机器学习', '计算机视觉', '人工智能'],
  },
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: '/api/ats/official/officialPostPosition/getPostInfoForSys',
    matchUrl: '/api/ats/official/officialPostPosition/getPostInfoForSys', replaceBrowserRequest: true,
    pageUrl: 'https://talent.hikvision.com/society/index', method: 'POST',
    body: { pageNum: page, pageSize, companyId: '', postName: keyword },
  }),
  extractItems: (payload) => payload?.data?.list || [],
  filterItem: (item, keyword) => JSON.stringify(item).toLocaleLowerCase('zh-CN').includes(keyword.toLocaleLowerCase('zh-CN')),
  createSeed: (item) => ({
    detailUrl: `https://talent.hikvision.com/home/socity/position?postId=${encodeURIComponent(item.postSecureId)}`,
    jobId: String(item.postSecureId || ''), metadata: { title: item.postName, raw_item: item },
    detailText: [`职位名称：${item.postName || ''}`, `职位类别：${item.positionType || ''}`,
      `工作地点：${item.locationDesc || ''}`, `发布时间：${item.updateTime || item.createTime || ''}`].join('\n'),
  }),
});
