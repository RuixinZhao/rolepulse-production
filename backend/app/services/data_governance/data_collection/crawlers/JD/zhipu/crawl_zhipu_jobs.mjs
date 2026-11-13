#!/usr/bin/env node
import { runFeishuAtsCrawler } from '../common/providers/index.mjs';
process.exitCode = await runFeishuAtsCrawler({ sourceName: '智谱AI', sourceDomain: 'zhipu-ai.jobs.feishu.cn', allowedDomains: ['zhipu-ai.jobs.feishu.cn'], defaultReferer: 'https://zhipu-ai.jobs.feishu.cn/zhipucampus/position/list', pageUrl: 'https://zhipu-ai.jobs.feishu.cn/zhipucampus/position/list?keywords={keyword}', detailUrlTemplate: 'https://zhipu-ai.jobs.feishu.cn/zhipucampus/position/{job_id}/detail', websitePath: 'zhipucampus', portalType: 1 });
