#!/usr/bin/env node
import { runFeishuAtsCrawler } from '../common/providers/index.mjs';
process.exitCode = await runFeishuAtsCrawler({ sourceName: '莉莉丝游戏', sourceDomain: 'lilithgames.jobs.feishu.cn', allowedDomains: ['lilithgames.jobs.feishu.cn'], defaultReferer: 'https://lilithgames.jobs.feishu.cn/career', pageUrl: 'https://lilithgames.jobs.feishu.cn/career/position/list?keywords={keyword}', detailUrlTemplate: 'https://lilithgames.jobs.feishu.cn/career/position/{job_id}/detail', websitePath: 'career', portalType: 2 });
