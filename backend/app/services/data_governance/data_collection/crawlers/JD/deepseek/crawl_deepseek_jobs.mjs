#!/usr/bin/env node
import { runBrowserDomCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: 'DeepSeek',
  sourceDomain: 'talent.deepseek.com',
  allowedDomains: ['talent.deepseek.com', 'app.mokahr.com'],
  defaultReferer: 'https://talent.deepseek.com/',
  pageUrl: 'https://talent.deepseek.com/',
  detailLinkSelector: 'a[href*="#/job/"], a[href*="/job/"]',
  searchInputSelector: 'input[placeholder*="搜索职位"]',
  filterDomText: true,
  fetchDomDetails: true,
  browserWaitMs: 10000,
  browserSearchWaitMs: 4000,
  browserDetailWaitMs: 3000,
  keywordAliases: {
    '前端': ['客户端'],
    '后端': ['服务端', 'Java', 'Python', '基础设施'],
    '数据挖掘': ['数据', '算法', '机器学习'],
  },
};

process.exitCode = await runBrowserDomCrawler(config);
