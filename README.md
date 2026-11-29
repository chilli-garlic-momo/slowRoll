# Slowroll

> **Judges: start with [docs/JUDGES.md](docs/JUDGES.md).** Video, a real audit trail and the agent transcript are all one click away; nothing needs to be installed.
>
> [Demo video (under 3 minutes)](https://youtu.be/fvUO4zq9TWQ) · [A real rollout's audit trail](https://github.com/chilli-garlic-momo/slowRoll/issues/30) · [Agent transcript](docs/agent-run.md) · [Run it locally](docs/LOCAL.md)

Health-gated progressive rollout for self-hosted, open-source [Flagsmith](https://flagsmith.com).

Slowroll ramps a feature flag through a percentage segment step by step, checks a health URL between steps, reverts automatically on bad health, pauses for a human approval before a chosen step, and keeps its status and audit trail in one GitHub issue. There is one config file and no server to run.

## Why this exists

Progressive rollouts for self-hosted, open-source Flagsmith. Flagsmith's own Release Pipelines is in closed beta according to its documentation. Slowroll is a small independent controller that covers the progressive-rollout part using only Flagsmith's Admin API and GitHub, so you can run it against a self-hosted instance today. It is not affiliated with Flagsmith.

| Need | How Slowroll does it |
|---|---|
| Gradual ramp | A `% Split` segment whose percentage is raised step by step |
| Automatic revert | Turns the segment override off after consecutive unhealthy checks |
| Human approval | A GitHub label, checked against the labeler's repo permission |
| Audit trail | One GitHub issue: a live status comment plus a timestamped comment per action |

What you give up: there is no UI, decisions happen once per tick (every few minutes in Actions), and Slowroll uses Flagsmith endpoints that are marked experimental (see [Limitations](#limitations)).

## How it works

```
rollout.yml (git)
      |
      v
slowroll tick  <-- GitHub Actions (schedule, workflow_dispatch, repository_dispatch) or a local loop
      | \
      |  +--> GitHub issue: status comment (state), approval label, audit trail
      v
Flagsmith: segment "slowroll:<flag>" with one % Split rule, plus a segment override on the flag
      | health check (HTTP GET)
      v
your health URL
```

The flag stays off in the environment default. A segment named `slowroll:<flag>` holds one `% Split` rule, and a segment override turns the flag on for that segment. Ramping raises the percentage. Halting turns the override off.

## How Slowroll uses Flagsmith

Everything Slowroll controls lives in Flagsmith, self-hosted and open source:

- **Segments and the `% Split` rule.** The rollout is a segment named `slowroll:<flag>` with one `% Split` rule. Ramping raises the percentage, so Flagsmith's own identity hashing decides who is in.
- **Segment overrides.** A segment override turns the flag on for that segment only. The flag stays off in the environment default. Halting turns the override off. This uses `/api/__future__/environments/...`, which Flagsmith marks experimental (see [Limitations](#limitations)).
- **The Admin API.** An organisation Admin API key looks up the project, features and segments, and creates what is missing. Nothing needs the dashboard once the key exists.
- **Identities and variants.** The demo app asks Flagsmith's identities endpoint (with the client-side environment key) which variant a user gets, and reads a second flag, `inject_errors`, to make treatment requests fail on purpose.

Slowroll does not use Flagsmith Experimentation or the Flagsmith SDKs. It fills a different gap: a gradual, health-gated rollout with an audit trail on a self-hosted instance.

## Quickstart

You need a running Flagsmith (tested on self-hosted 2.292.0, see [deploy-render.md](docs/deploy-render.md)), Python 3.11+ with [uv](https://docs.astral.sh/uv/), and a GitHub repo you can write issues to. It should take about five minutes.

No cloud accounts? [docs/LOCAL.md](docs/LOCAL.md) runs Flagsmith in Docker (`docker-compose.yml`), the demo app and the controller on your own machine, with GitHub as the only outside service.

**1. In Flagsmith**

- Create a boolean flag, for example `quickstart_demo`, and leave it **off** in your environment.
- Find the **project id** (the number after `/project/` in the dashboard URL) and the environment's **client-side environment key** (Environment settings, Keys).
- Create an organisation **Admin API key** (Organisation Settings, API Keys).

**2. Set your credentials and values.** Replace each value, and keep secrets out of shared terminals:

```bash
export FLAGSMITH_API_URL=https://your-flagsmith.example.com   # no trailing slash
export FLAGSMITH_API_KEY=your-admin-api-key
export GITHUB_TOKEN=a-token-with-issues-write                  # fine-grained token: Issues read and write on the repo
export GITHUB_REPOSITORY=your-name/your-repo
export FS_PROJECT=1                                            # your project id
export FS_ENV_KEY=your-client-side-environment-key
```

**3. Write `rollout.yml`** and a stand-in health endpoint. The variables above fill in the config, so there is nothing to edit by hand:

```bash
cat > rollout.yml <<YML
flag: quickstart_demo
project: $FS_PROJECT
environment: $FS_ENV_KEY
steps: [10, 50, 100]
soak: 10s
health:
  url: http://127.0.0.1:8000/health.json
YML

echo '{"healthy": true}' > health.json
python3 -m http.server 8000 &
```

**4. Check, plan, apply**

```bash
slowroll() { uvx --from git+https://github.com/chilli-garlic-momo/slowRoll slowroll "$@"; }
slowroll doctor rollout.yml
slowroll plan rollout.yml
slowroll apply rollout.yml
```

`doctor` prints one line per check and should end with six `ok` lines (the segment line may say it is missing, which is fine). `plan` shows what `apply` would do and writes nothing. `apply` creates the segment, a disabled override, two labels and the tracking issue, and is safe to run again.

**5. Ramp**

```bash
slowroll loop rollout.yml --every 10s
```

You should see `ADVANCE` to 10%, 50% and 100%, then `FINISH`. Open the issue `Slowroll: quickstart_demo` to read the audit trail. To see a revert, edit `health.json` to `{"healthy": false}` during a run: two unhealthy ticks in a row halt the rollout. Stop the loop with Ctrl-C and the web server with `kill %1`.

Prefer `pip`? `pip install git+https://github.com/chilli-garlic-momo/slowRoll` gives you the `slowroll` command. To clean up afterwards, delete the segment `slowroll:quickstart_demo` in the dashboard.

## Commands

| Command | What it does |
|---|---|
| `slowroll doctor rollout.yml` | Checks reachability, auth, project, feature id, that the environment default is off, and whether the segment exists |
| `slowroll plan rollout.yml` | Same as `apply --dry-run` |
| `slowroll apply rollout.yml [--dry-run]` | Creates the segment, a disabled override and the issue if missing. Refuses if the flag is on in the environment default |
| `slowroll tick rollout.yml [--dry-run]` | One decision step |
| `slowroll loop rollout.yml --every 10s` | Runs `tick` forever. Gives up after five failed ticks in a row. For demos |
| `slowroll status rollout.yml` | Prints state and current percent |
| `slowroll halt rollout.yml [--reason text]` | Override off, status halted |
| `slowroll reset rollout.yml` | Override off, segment back to the first step, state idle |

Exit codes: `0` success (a tick that halted is still a success), `2` invalid config, `1` anything else. Errors are one line on stderr, and a halt also prints a GitHub Actions `::warning::` line.

When a rollout finishes, its issue is closed and later ticks say so and exit 0. To run the same flag again, use `reset` and then `apply`.

## Configuration

```yaml
flag: new_checkout
project: 12
environment: <environment-client-key>
steps: [5, 25, 50, 100]
soak: 10m
approval:
  before_step: 50
health:
  url: https://demo.example.app/api/health
  fail_after: 2
  unknown_comment_every: 6
github:
  repo: owner/name
```

| Key | Meaning |
|---|---|
| `flag` | Name of a boolean feature |
| `project` | Flagsmith project id |
| `environment` | Environment client key |
| `steps` | Strictly increasing percentages from 1 to 100 |
| `soak` | Minimum time at a step before the next one, like `30s`, `10m` or `2h` |
| `approval.before_step` | Optional. One of `steps`. Steps at or above it need an approval |
| `health.url` | Must start with `http://` or `https://` |
| `health.fail_after` | Consecutive unhealthy ticks that halt the rollout. Default 2 |
| `health.unknown_comment_every` | Post a comment on every Nth consecutive unknown tick. Default 6 |
| `github.repo` | `owner/name`. Overrides `GITHUB_REPOSITORY`. Leave it out in a template so each copy uses its own repo |

Every validation error is reported at once, and unknown keys are an error. Environment variables: `FLAGSMITH_API_URL`, `FLAGSMITH_API_KEY` (admin key, sent as `Authorization: Api-Key`), `GITHUB_TOKEN` (issues read and write) and `GITHUB_REPOSITORY`. Leading and trailing whitespace in them is ignored.

## Health contract

Slowroll sends `GET` to `health.url` with a 10 second timeout. The response must be JSON:

```json
{"healthy": true, "detail": "optional text"}
```

`healthy` is `true`, `false` or `null`, where `null` means unknown. Anything else (timeout, non-200, bad JSON, wrong type) is treated as unknown, with the reason as the detail. **Slowroll never reverts on unknown.** It holds the current step and reports every Nth unknown tick in the issue.

## Approval gate and trust model

Set `approval.before_step` and Slowroll stops before that step with status `waiting`. A human continues the rollout by adding the label `slowroll/approve` to the issue.

- The label counts only if the **latest** labeled event has no later unlabeled event, the person who added it is a real user (not a bot), and their repository permission is `admin`, `maintain` or `write`.
- Removing the label withdraws the approval.
- Slowroll itself never adds the label.
- **Anyone with write access to the repo can approve.** There is no separate approver list.
- There is one gate. An approval covers every step at or above `before_step`.

## GitHub Actions

Copy `examples/slowroll-workflow.yml` to `.github/workflows/slowroll.yml`, add the repository secrets `FLAGSMITH_API_URL` and `FLAGSMITH_API_KEY`, and commit a `rollout.yml`. The workflow runs on a schedule, on `workflow_dispatch`, and on `repository_dispatch` (`slowroll-tick` and `slowroll-halt`). Runs never overlap.

Set the secrets so they carry no trailing newline:

```bash
printf '%s' "$FLAGSMITH_API_URL" | gh secret set FLAGSMITH_API_URL
printf '%s' "$FLAGSMITH_API_KEY" | gh secret set FLAGSMITH_API_KEY
```

GitHub's cron is best effort and can run late, so use an external pinger such as cron-job.org that calls `workflow_dispatch` every five minutes. Give it a fine-grained token limited to your repo with only **Actions: Read and write**:

```bash
curl -X POST \
  -H "Authorization: Bearer $PINGER_TOKEN" \
  -H "Accept: application/vnd.github+json" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  https://api.github.com/repos/OWNER/REPO/actions/workflows/slowroll.yml/dispatches \
  -d '{"ref":"main"}'
```

An emergency halt from anywhere, with a token that can send `repository_dispatch` (it needs Contents write, so keep it away from the pinger):

```bash
curl -X POST \
  -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/OWNER/REPO/dispatches \
  -d '{"event_type":"slowroll-halt"}'
```

## MCP server (optional)

`slowroll-mcp` is a small [MCP](https://modelcontextprotocol.io) server over stdio with exactly three tools:

| Tool | What it does |
|---|---|
| `rollout_plan` | Validates a rollout config, writes it to a new branch and opens a pull request. It never merges and never starts anything |
| `rollout_status` | Reports status, step, percent and override |
| `rollout_halt` | Turns the override off and marks the rollout halted |

There is deliberately no approve tool, so an agent cannot pass the human gate. A planned rollout starts only after a person merges the pull request and runs `slowroll apply`.

Install and register it (the server needs `FLAGSMITH_API_URL`, `FLAGSMITH_API_KEY`, `GITHUB_TOKEN` and `GITHUB_REPOSITORY` in its environment; `GITHUB_TOKEN` also needs Contents and Pull requests write for `rollout_plan`):

```bash
git clone https://github.com/chilli-garlic-momo/slowRoll && cd slowRoll
uv venv && source .venv/bin/activate
uv pip install -e '.[mcp]'
claude mcp add --transport stdio slowroll -- /path/to/launcher.sh
```

where `launcher.sh` exports those variables and ends with `exec /path/to/slowRoll/.venv/bin/slowroll-mcp`, which keeps secrets out of the client's config. Any MCP client that can launch a stdio command works the same way.

What has been tested: the server's tool list and error handling through automated tests, a real handshake with Claude Code's connection check, and a scripted MCP client (`scripts/mcp_demo.py`) that opened a real pull request. A live run was done with `openai/gpt-oss-120b` through Groq using `scripts/agent_demo.py`: the model called `rollout_plan`, which opened a real pull request, and `rollout_status`, and a person merged and approved nothing. It was a single run and a model has not exercised `rollout_halt`. Transcript: [docs/agent-run.md](docs/agent-run.md).

`scripts/agent_demo.py` is a small agent loop for doing that with any OpenAI-compatible chat API that supports tool calling, including free tiers and local models, so you do not need a paid coding assistant. Its automated tests run the loop against this repo's real tool schemas and a real stdio MCP server, with a scripted stand-in for the model. See [docs/LOCAL.md](docs/LOCAL.md#8-let-an-ai-model-drive-the-mcp-server-optional).

## Demo

`demo/` is a small Vercel app with simulated traffic. `/api/checkout` returns a control or treatment variant from Flagsmith, a chaos flag (`inject_errors`) makes treatment requests fail, and `/api/health` compares the two error rates using counters in Upstash Redis. `demo/loadgen.py` generates the traffic. **All demo traffic is simulated.** `scripts/demo.sh` and [docs/DEMO.md](docs/DEMO.md) run the full sequence. `demo/local_demo.py` is a standard-library stand-in for the Vercel and Upstash app (same routes, same health rule, counters in memory) so the demo also runs with no cloud accounts; see [docs/LOCAL.md](docs/LOCAL.md).

The demo's health endpoint says `healthy: null` when treatment has between 1 and 9 requests in the window, and `true` when treatment has none yet but control has baseline traffic. Without that second rule a rollout could never leave its idle state, because treatment only gets traffic after the first step. The side effect is that a very short `soak` can advance a step before treatment traffic exists. Use a `soak` of at least a minute or two with real traffic.

## Limitations

- **Experimental Flagsmith endpoints.** Slowroll uses `/api/__future__/environments/...`, which Flagsmith documents as experimental. They do not work when change requests are enabled, and they do not support identity overrides. Pin your Flagsmith image tag. Tested only against self-hosted 2.292.0. Flagsmith Cloud is untested.
- **Boolean flags only.**
- **One approval gate.**
- **1 percent granularity.** Percentages are 1 to 100, even though the instance we tested also accepted 0.
- **GitHub cron is best effort.** Use an external pinger.
- **Tick resolution.** Decisions happen once per tick, so a `soak` shorter than your tick interval is effectively one tick.
- **Tested with simulated traffic only.** The demo's health signal is a comparison of error rates. Production health endpoints are yours to define.
- **GitHub API version header.** Slowroll sends `X-GitHub-Api-Version: 2022-11-28`, which GitHub currently marks deprecated with a sunset date in 2028.

## Troubleshooting

Start with `slowroll doctor rollout.yml`. It prints `ok` or `FAIL` per check.

| Symptom | Likely cause and fix |
|---|---|
| `FAIL reachable` | Wrong `FLAGSMITH_API_URL`, or a free-tier instance that is asleep. Retry for a minute |
| `FAIL auth` with 401 or 403 | Wrong or revoked admin API key |
| `FAIL project` | Wrong `project` id |
| `FAIL feature id` | The flag name is wrong or it is in a different project |
| `environment_not_found` | `environment` must be the client-side environment key |
| `FAIL environment default` | The flag is on in the environment default. Turn it off, then `apply` |
| `segment: missing` | Not an error. `apply` creates it |
| `no open issue ...; run slowroll apply` | Nothing was applied yet |
| `InvalidURL` or `InvalidHeader` | A stray newline in a secret. Set Actions secrets with `printf '%s'` |
| `status comment has no state marker` | The first issue comment was edited by hand. Run `slowroll apply` |
| GitHub error ending in `(needs: ...)` | Give the token or workflow exactly that permission |

## Development

```bash
pip install -e '.[dev,mcp]'
python -m pytest
```

MIT licensed.
