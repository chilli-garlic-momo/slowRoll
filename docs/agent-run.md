# Agent run

Model: `openai/gpt-oss-120b` via an OpenAI-compatible API. Tools: the Slowroll MCP server (plan, status, halt; no approve).

```
tools offered: rollout_plan, rollout_status, rollout_halt

[1] agent calls rollout_plan({"config": {"approval": {"before_step": 50}, "environment": "gQbzMzYXZcecaARSR2DSrL", "flag": "new_checkout", "github": {"repo": "chilli-garlic-momo/slowRoll"}, "health": {"fail_after": 2, "unknown_comment_every": 6, "url": "http://127.0.0.1:8080/api/health"}, "project": 1, "soak": "10m", "steps": [5, 25, 50, 100]}})
    result: opened pull request https://github.com/chilli-garlic-momo/slowRoll/pull/17 from branch slowroll/new_checkout-20261128-200715

[2] agent calls rollout_status({"config": "rollout.local.yml"})
    result: new_checkout: status=idle step=-1 percent=5 override=off strikes=0 unknown=0

agent: I created a pull request for the rollout with the given configuration (see PR #17). Then I queried its status, which reports `status=idle` at step ‑1 with a 5 % target and the override off. A person now needs to merge the PR to start the rollout and approve the gated step when it reaches step 50.
```
