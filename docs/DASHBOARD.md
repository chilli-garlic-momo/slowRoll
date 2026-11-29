# Live dashboard

`slowroll dashboard` serves a read-only status page for one rollout. It shows the status, the current percent, whether the segment override is on, the health verdict, unhealthy strikes against `fail_after`, the steps (with the approval gate marked) and the audit trail from the GitHub issue, newest first. It is useful for a demo and for watching a rollout without refreshing an issue page.

```bash
slowroll dashboard rollout.local.yml            # http://127.0.0.1:8090
slowroll dashboard rollout.yml --port 9000 --refresh 15
```

It uses the same environment variables as `slowroll status` (`FLAGSMITH_API_URL`, `FLAGSMITH_API_KEY`, `GITHUB_TOKEN`, `GITHUB_REPOSITORY`) and the same config file.

- **Read-only.** It never writes to Flagsmith or GitHub, and the server answers POST, PUT, PATCH and DELETE with 405. It cannot approve, halt or advance anything.
- **Upstream calls do not grow with viewers.** The server keeps one snapshot and refreshes it at most every `--refresh` seconds (default 10, minimum 2). Each refresh makes roughly six GitHub and Flagsmith calls, so the default is well inside GitHub's hourly limit.
- **Local only by default.** It binds to 127.0.0.1 and has no login. Do not expose it with `--host 0.0.0.0` on a network you do not trust: the audit trail comes from your issue.
- **Errors stay visible.** If GitHub or Flagsmith fails, the page keeps the last good data and lists the error at the bottom.
- **Tick separately.** The dashboard only watches. Run `slowroll loop` (or the GitHub Action) in another terminal to make the rollout move.

On a free-tier Flagsmith (see [deploy-render.md](deploy-render.md)) each refresh adds requests, so close the dashboard tab before you rehearse a load test.
