#!/usr/bin/env node
import { runBrowserDomCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '宇树科技',
  sourceDomain: 'www.unitree.com',
  allowedDomains: ['www.unitree.com', 'unitree.com'],
  defaultReferer: 'https://www.unitree.com/cn/position/',
  pageUrl: 'https://www.unitree.com/cn/position/',
  detailLinkSelector: 'a[href*="/cn/position/"]',
  searchInputSelector: 'input[placeholder*="职位关键字"]',
  filterDomText: true,
  fetchDomDetails: true,
  browserWaitMs: 6000,
  browserSearchWaitMs: 2500,
  browserDetailWaitMs: 2000,
  keywordAliases: {
    '前端': ['客户端'],
    '后端': ['服务端', 'Java', 'Python'],
    '数据挖掘': ['数据', '算法', '机器学习'],
  },
};

process.exitCode = await runBrowserDomCrawler(config);
