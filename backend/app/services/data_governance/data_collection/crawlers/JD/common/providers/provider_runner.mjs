import { runCrawler } from '../enterprise_job_crawler.mjs';

export function createProviderRunner(kind) {
  return async function runProviderCrawler(config) {
    return runCrawler({ ...config, kind });
  };
}
