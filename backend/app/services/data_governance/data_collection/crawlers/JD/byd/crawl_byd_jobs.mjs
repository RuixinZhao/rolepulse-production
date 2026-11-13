#!/usr/bin/env node
import { runBydCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '比亚迪',
  sourceDomain: 'job.byd.com',
  allowedDomains: ['job.byd.com'],
  defaultReferer: 'https://job.byd.com/portal/mobile/social-position-list',
  pageUrl: 'https://job.byd.com/portal/mobile/social-position-details',
  apiUrl: 'https://job.byd.com/portal/api/portal-api/position/queryList',
  detailApiUrl: 'https://job.byd.com/portal/api/portal-api/position/queryDetail',
  requestUserAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36',
  apiTimeoutMs: 30000,
  apiAttempts: 2,
  keywordAliases: {
    '前端': ['Web', '软件开发', '软件'],
    '后端': ['服务端', 'Java', 'Python', '软件开发'],
    '数据挖掘': ['算法', '机器学习', '人工智能', '软件'],
  },
};

process.exitCode = await runBydCrawler(config);
