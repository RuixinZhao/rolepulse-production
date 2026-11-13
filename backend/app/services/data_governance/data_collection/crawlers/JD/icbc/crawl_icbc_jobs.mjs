#!/usr/bin/env node
import { runJsonApiCrawler } from '../common/providers/index.mjs';

function extractItems(payload) {
  const data = payload?.data ?? payload;
  return data?.dataList || data?.postList || data?.list || [];
}

process.exitCode = await runJsonApiCrawler({
  sourceName: '中国工商银行',
  sourceDomain: 'job.icbc.com.cn',
  allowedDomains: ['job.icbc.com.cn'],
  defaultReferer: 'https://job.icbc.com.cn/pc/index.html#/main/social/home/post',
  keywordAliases: { AI: ['AI', '人工智能'] },
  buildSearchRequest: () => ({
    url: 'https://job.icbc.com.cn/icbc/trmo/post/qryPostList',
    method: 'POST',
    transport: 'curl',
    headers: { 'content-type': 'application/json;charset=UTF-8' },
    body: {
      public: { call_app: 'F-TRM' },
      private: { recruitType: 'R00302', page: 1, pageSize: 100 },
    },
  }),
  extractItems,
  filterItem: (item, keyword) => JSON.stringify(item)
    .toLocaleLowerCase('zh-CN')
    .includes(keyword.toLocaleLowerCase('zh-CN')),
  createSeed: (item) => {
    const jobId = String(item.postId || item.publishPostId || item.postIsn || item.id || '');
    if (!jobId) return null;
    return {
      detailUrl: `https://job.icbc.com.cn/pc/index.html#/main/social/postDetail/${encodeURIComponent(jobId)}`,
      jobId,
      metadata: {
        title: item.postName || item.publishPostName || item.name,
        raw_item: item,
        collection_method: 'official_browser_api',
      },
      detailText: JSON.stringify(item),
    };
  },
});
