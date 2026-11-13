#!/usr/bin/env node
import { runFeishuAtsCrawler } from '../common/providers/index.mjs';
process.exitCode = await runFeishuAtsCrawler({ sourceName: '叠纸游戏', sourceDomain: 'career.papegames.com', allowedDomains: ['career.papegames.com'], defaultReferer: 'https://career.papegames.com/social', pageUrl: 'https://career.papegames.com/social/position/list?keywords={keyword}', detailUrlTemplate: 'https://career.papegames.com/social/position/{job_id}/detail', websitePath: 'social', portalType: 2 });
