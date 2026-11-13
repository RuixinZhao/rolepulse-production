export function parseArgs(argv, defaultUserAgent) {
  const args = { keyword: [], detailUrl: [], pages: 1, pageSize: 10, limit: 100, delay: 3,
    jitter: 1.5, output: 'Data/enterprise_raw_jobs.txt', userAgent: defaultUserAgent, strictRobots: false };
  for (let index = 0; index < argv.length; index += 1) {
    const key = argv[index]; const next = argv[index + 1];
    if (key === '--keyword') { args.keyword.push(next); index += 1; }
    else if (key === '--detail-url') { args.detailUrl.push(next); index += 1; }
    else if (key === '--pages') { args.pages = Number(next); index += 1; }
    else if (key === '--page-size') { args.pageSize = Number(next); index += 1; }
    else if (key === '--limit') { args.limit = Number(next); index += 1; }
    else if (key === '--delay') { args.delay = Number(next); index += 1; }
    else if (key === '--jitter') { args.jitter = Number(next); index += 1; }
    else if (key === '--output') { args.output = next; index += 1; }
    else if (key === '--user-agent') { args.userAgent = next; index += 1; }
    else if (key === '--strict-robots') { args.strictRobots = true; }
  }
  return args;
}
