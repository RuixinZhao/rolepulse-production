#!/usr/bin/env node
import { runFeishuAtsCrawler } from '../common/providers/index.mjs';
process.exitCode = await runFeishuAtsCrawler({ sourceName: 'MiniMax', sourceDomain: 'vrfi1sk8a0.jobs.feishu.cn', allowedDomains: ['vrfi1sk8a0.jobs.feishu.cn'], defaultReferer: 'https://vrfi1sk8a0.jobs.feishu.cn/index/', pageUrl: 'https://vrfi1sk8a0.jobs.feishu.cn/index/position/list?keywords={keyword}', detailUrlTemplate: 'https://vrfi1sk8a0.jobs.feishu.cn/index/position/{job_id}/detail', websitePath: 'index', portalType: 2 });
