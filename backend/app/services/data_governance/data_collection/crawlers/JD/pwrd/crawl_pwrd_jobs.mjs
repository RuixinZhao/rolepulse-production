#!/usr/bin/env node
import { runMokaCrawler } from '../common/providers/index.mjs';
process.exitCode = await runMokaCrawler({ sourceName: '完美世界', sourceDomain: 'app.mokahr.com', allowedDomains: ['app.mokahr.com'], orgId: 'pwrd', siteId: '172467', defaultReferer: 'https://app.mokahr.com/campus-recruitment/pwrd/172467?locale=zh-CN', pageUrl: 'https://app.mokahr.com/campus-recruitment/pwrd/172467?locale=zh-CN' });
