#!/usr/bin/env node
import { runStaticPageCrawler } from '../common/providers/index.mjs';

process.exitCode = await runStaticPageCrawler({
  sourceName: '中芯国际', sourceDomain: 'smics.zhiye.com', allowedDomains: ['smics.zhiye.com'],
  defaultReferer: 'https://smics.zhiye.com/social',
  pageUrl: 'https://smics.zhiye.com/social/?PageIndex={page}&ky={keyword}',
  keywordAliases: {},
  detailPatterns: ['/socialxq\\?jobId=[^"\\\'<>\\s]+'],
});
