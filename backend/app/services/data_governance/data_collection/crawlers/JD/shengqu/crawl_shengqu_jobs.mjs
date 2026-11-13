#!/usr/bin/env node
import { runMokaCrawler } from '../common/providers/index.mjs';
process.exitCode = await runMokaCrawler({ sourceName: '盛趣游戏', sourceDomain: 'app.mokahr.com', allowedDomains: ['app.mokahr.com'], orgId: 'shengqu', siteId: '4077', defaultReferer: 'https://app.mokahr.com/apply/shengqu/4077?locale=zh-CN', pageUrl: 'https://app.mokahr.com/apply/shengqu/4077?locale=zh-CN' });
