#!/usr/bin/env node
import { runMokaCrawler } from '../common/providers/index.mjs';

process.exitCode = await runMokaCrawler({
  sourceName: '月之暗面', sourceDomain: 'app.mokahr.com',
  allowedDomains: ['app.mokahr.com', 'careers.kimi.com'], orgId: 'moonshot', siteId: '148506',
  defaultReferer: 'https://app.mokahr.com/apply/moonshot/148506?locale=zh-CN',
  pageUrl: 'https://app.mokahr.com/apply/moonshot/148506?locale=zh-CN',
  keywordAliases: {
    '前端': ['Web', '客户端', 'JavaScript', 'TypeScript'],
    '后端': ['服务端', 'Python', 'C++', '基础架构'],
    '数据挖掘': ['数据', '算法', '机器学习', '大模型', '人工智能'],
  },
});
