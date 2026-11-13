#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

process.exitCode = await runJsonApiCrawler({
  sourceName: '小红书', sourceDomain: 'job.xiaohongshu.com', allowedDomains: ['job.xiaohongshu.com'],
  defaultReferer: 'https://job.xiaohongshu.com/social', collectionMethod: 'xiaohongshu_official_position_api',
  keywordAliases: {},
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: 'https://job.xiaohongshu.com/websiterecruit/position/pageQueryPosition', method: 'POST',
    headers: { 'Content-Type': 'application/json;charset=UTF-8' },
    body: { positionName: keyword, pageNum: page, pageSize, recruitType: 'social' },
  }),
  extractItems: (payload) => payload?.data?.list || [],
  createSeed: (item) => ({
    detailUrl: `https://job.xiaohongshu.com/social/position/${encodeURIComponent(item.positionId)}`,
    jobId: String(item.positionId || ''), metadata: { title: item.positionName, raw_item: item },
    detailText: [
      `职位名称：${item.positionName || ''}`, `工作地点：${item.workplace || ''}`,
      `职位类别：${item.jobType || ''}`, `发布时间：${item.publishTime || ''}`,
      `岗位职责：${item.duty || ''}`, `任职要求：${item.qualification || ''}`,
    ].join('\n'),
  }),
});
