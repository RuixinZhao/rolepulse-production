#!/usr/bin/env node
import { runMokaCrawler } from '../common/providers/index.mjs';
process.exitCode = await runMokaCrawler({ sourceName: '鹰角网络', sourceDomain: 'jobs.hypergryph.com', allowedDomains: ['jobs.hypergryph.com', 'career.hypergryph.com'], orgId: 'hypergryph', siteId: '26325', defaultReferer: 'https://jobs.hypergryph.com/apply/hypergryph/26325?locale=zh-CN', pageUrl: 'https://jobs.hypergryph.com/apply/hypergryph/26325?locale=zh-CN' });
