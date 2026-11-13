#!/usr/bin/env node
import { runMokaCrawler } from '../common/providers/index.mjs';
process.exitCode = await runMokaCrawler({ sourceName: '悠星网络', sourceDomain: 'app.mokahr.com', allowedDomains: ['app.mokahr.com'], orgId: 'yostar', siteId: '145292', defaultReferer: 'https://app.mokahr.com/social-recruitment/yostar/145292?locale=zh-CN', pageUrl: 'https://app.mokahr.com/social-recruitment/yostar/145292?locale=zh-CN' });
