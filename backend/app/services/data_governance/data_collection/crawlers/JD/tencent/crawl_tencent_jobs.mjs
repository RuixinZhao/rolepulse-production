#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

process.exitCode = await runJsonApiCrawler({
  sourceName: '腾讯',
  sourceDomain: 'careers.tencent.com',
  allowedDomains: ['careers.tencent.com'],
  defaultReferer: 'https://careers.tencent.com/home.html',
  pageUrl: 'https://careers.tencent.com/home.html',
  collectionMethod: 'tencent_official_public_api',
  buildSearchRequest: ({ keyword, page, pageSize }) => ({
    url: `https://careers.tencent.com/tencentcareer/api/post/Query?${new URLSearchParams({
      keyword,
      pageIndex: String(page),
      pageSize: String(pageSize),
      language: 'zh-cn',
      area: 'cn',
    })}`,
    headers: {
      Accept: 'application/json,text/plain,*/*',
      'Accept-Language': 'zh-CN,zh;q=0.9',
    },
  }),
  extractItems: (payload) => payload?.Data?.Posts || [],
  createSeed: (item) => {
    const jobId = String(item?.PostId || '');
    if (!jobId || !item?.RecruitPostName) return null;
    return {
      detailUrl: `https://careers.tencent.com/jobdesc.html?postId=${encodeURIComponent(jobId)}`,
      jobId,
      metadata: item,
      detailText: [
        `职位名称：${item.RecruitPostName || ''}`,
        `工作地点：${item.LocationName || ''}`,
        `事业群：${item.BGName || ''}`,
        `产品：${item.ProductName || ''}`,
        `职位类别：${item.CategoryName || ''}`,
        `岗位职责及要求：${item.Responsibility || ''}`,
        `工作经验：${item.RequireWorkYearsName || ''}`,
        `更新时间：${item.LastUpdateTime || ''}`,
      ].join('\n'),
    };
  },
});
