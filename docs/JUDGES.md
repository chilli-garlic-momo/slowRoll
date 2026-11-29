# For judges: evaluate Slowroll without setting anything up

You do not need Docker, a Flagsmith account or a token for steps 1 to 4. Step 5 is optional and takes about 15 minutes.

| # | What to do | What you will see | Time |
|---|---|---|---|
| 1 | Watch the demo video: https://youtu.be/fvUO4zq9TWQ | A real rollout on self-hosted Flagsmith: ramp, approval gate, automatic revert, and an AI agent proposing a rollout through MCP | under 3 min |
| 2 | Open the rollout issue: https://github.com/chilli-garlic-momo/slowRoll/issues/30 | The audit trail Slowroll wrote: a live status comment and one timestamped comment per action | 1 min |
| 3 | Open the pull request an agent proposed: [`docs/agent-run.md`](agent-run.md) | The full transcript of `openai/gpt-oss-120b` calling `rollout_plan` and `rollout_status` through the MCP server | 2 min |
| 4 | Check the tests: the Actions tab on this repo | CI runs 190 tests on every push, including the MCP server | 1 min |
| 5 | Optional: run it yourself with [`docs/LOCAL.md`](LOCAL.md) | The whole demo on one machine with Docker; the only outside account is GitHub | 15 min |

## Where each hackathon question is answered

| Question | Evidence |
|---|---|
| Which tracks | Track 02 (AI Agents and Feature Flags) and Track 03 (Build on Open Source Flagsmith) |
| Track 02: how does the agent use Flagsmith | [`src/slowroll/mcp_server.py`](../src/slowroll) exposes three tools: `rollout_plan` (opens a PR), `rollout_status`, `rollout_halt`. [`docs/agent-run.md`](agent-run.md) is a real run. |
| Track 02: where does a human approve | Two gates: the agent can only open a pull request, and the rollout waits for the GitHub label `slowroll/approve` before the configured step. There is no approve tool. |
| Track 03: self-hosted Flagsmith | [`docker-compose.yml`](../docker-compose.yml) pins `flagsmith/flagsmith:2.292.0`; [`docs/deploy-render.md`](deploy-render.md) is the hosted setup and what went wrong. |
| Track 03: reusable by others | One `rollout.yml`, a reusable GitHub Action (`action.yml`), `pip install` from the repo |

## What is real and what is simulated

The Flagsmith instance, the segment and override changes, the GitHub issue and labels, and the agent run are real. The traffic that makes health change is simulated by `demo/loadgen.py`, and the demo page says so.

## Known limits

Slowroll uses Flagsmith endpoints marked experimental (`/api/__future__`), so it is pinned to 2.292.0. Decisions happen once per tick. There is no UI of its own beyond the read-only `slowroll dashboard`. The agent demo was a single run.
