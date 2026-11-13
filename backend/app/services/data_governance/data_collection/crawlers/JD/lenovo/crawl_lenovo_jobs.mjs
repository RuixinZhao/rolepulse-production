#!/usr/bin/env node
import { runLenovoCrawler } from '../common/providers/index.mjs';

const config = {
  sourceName: '联想',
  sourceDomain: 'talent.lenovo.com.cn',
  allowedDomains: ['talent.lenovo.com.cn'],
  defaultReferer: 'https://talent.lenovo.com.cn/position?projectType=1',
  pageUrl: 'https://talent.lenovo.com.cn/position?projectType=1',
  apiUrl: 'https://talent.lenovo.com.cn/gateway/jobBase/list',
  keywordAliases: {
    '前端': ['客户端', '软件开发'],
    '后端': ['服务端', 'Java', 'Python', '软件开发'],
    '数据挖掘': ['数据', '算法', '机器学习', '数据科学'],
  },
};

process.exitCode = await runLenovoCrawler(config);
