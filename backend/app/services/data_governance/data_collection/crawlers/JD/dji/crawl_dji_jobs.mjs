#!/usr/bin/env node
import { runBrowserDomCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '大疆创新',
  sourceDomain: 'we.dji.com',
  allowedDomains: ['we.dji.com', 'apply.careers.dji.com'],
  defaultReferer: 'https://we.dji.com/zh-CN/social?page=1',
  pageUrl: 'https://we.dji.com/zh-CN/social?page={page}',
  detailLinkSelector: 'a[href*="#/job/"]',
  searchInputSelector: 'input[placeholder="搜索职位关键词"]',
  searchPressEnter: false,
  filterDomText: true,
  fetchDomDetails: true,
  browserWaitMs: 15000,
  browserSearchWaitMs: 8000,
  browserDetailWaitMs: 5000,
};

process.exitCode = await runBrowserDomCrawler(config);
