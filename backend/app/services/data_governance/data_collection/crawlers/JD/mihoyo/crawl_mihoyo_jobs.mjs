#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

process.exitCode = await runJsonApiCrawler({
  sourceName: '米哈游', sourceDomain: 'jobs.mihoyo.com', allowedDomains: ['jobs.mihoyo.com'],
  defaultReferer: 'https://jobs.mihoyo.com/#/position?competencyTypes%5B0%5D=1',
  collectionMethod: 'mihoyo_official_public_api',
  keywordAliases: {
    '前端': ['Web', '客户端', '游戏开发', 'JavaScript'],
    '后端': ['服务端', '游戏服务器', 'Java', 'C++'],
    '数据挖掘': ['数据分析', '算法', '机器学习', '人工智能'],
  },
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://ats.openout.mihoyo.com/ats-portal/v1/job/list', method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Release-Tag': 'v26.9.0-260805', 'current-request': 'request' },
    body: { keyword, competencyTypes: ['1'], pageNo: page, pageSize, channelDetailIds: [1], hireType: 0 },
  }),
  extractItems: (payload) => payload?.data?.list || [],
  createSeed: (item) => ({
    detailUrl: `https://jobs.mihoyo.com/#/position/${encodeURIComponent(item.id)}`,
    jobId: String(item.id || ''), metadata: { title: item.title, raw_item: item },
    detailRequest: { url: 'https://ats.openout.mihoyo.com/ats-portal/v1/job/info', parser: 'mihoyo-ats',
      body: { id: String(item.id), channelDetailIds: [1], hireType: 0 } },
  }),
});
