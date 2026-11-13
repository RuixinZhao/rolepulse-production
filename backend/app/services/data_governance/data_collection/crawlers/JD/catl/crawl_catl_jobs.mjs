#!/usr/bin/env node
import { runMokaCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '宁德时代',
  sourceDomain: 'talent.catl.com',
  allowedDomains: ['talent.catl.com'],
  orgId: 'catlhr',
  siteId: '98098',
  defaultReferer: 'https://talent.catl.com/social-recruitment/catlhr/98098?locale=zh-CN',
  pageUrl: 'https://talent.catl.com/social-recruitment/catlhr/98098?locale=zh-CN',
  keywordAliases: {
    '前端': ['客户端', '软件开发'],
    '后端': ['服务端', 'Java', 'Python', '软件开发'],
    '数据挖掘': ['数据', '算法', '机器学习', '数智化'],
  },
};

process.exitCode = await runMokaCrawler(config);
