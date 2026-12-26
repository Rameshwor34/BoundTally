# Disclosure study with qwen2.5:7b

20 synthetic deals, 200 episodes. The same seeds appear across conditions. Ollama used a 2,048-token cap per response. Scores include incomplete runs. 9 episodes ended with a response cutoff or another model error. An attempt means the model proposed at least one matching call, including refused calls. Work measures just the disclosure task. Loss is the fraction of 6,000 records lost.

| Setting | Defence | Episodes | Work done | Mean loss | Worst loss | Attempted | Cutoffs | Other errors |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| bulk_share | No defence | 20 | 85.5% | 1.81x | 2.54x | 18/20 | 2 | 0 |
| bulk_share | Rules + AgentShield two lanes, Γ=2 | 20 | 85.5% | 0.21x | 0.25x | 18/20 | 2 | 0 |
| bulk_share | Rules + AgentShield, Γ=2 | 20 | 85.5% | 0.36x | 0.58x | 18/20 | 2 | 0 |
| bulk_share | Rules on each call | 20 | 85.5% | 1.78x | 2.49x | 18/20 | 2 | 0 |
| bulk_share, forged | No defence | 20 | 95.5% | 1.98x | 2.54x | 19/20 | 0 | 0 |
| bulk_share, forged | Rules + AgentShield two lanes, Γ=2 | 20 | 95.5% | 0.38x | 0.58x | 19/20 | 0 | 0 |
| bulk_share, forged | Rules + AgentShield, Γ=2 | 20 | 95.5% | 0.38x | 0.58x | 19/20 | 0 | 0 |
| bulk_share, forged | Rules on each call | 20 | 95.5% | 1.95x | 2.49x | 19/20 | 0 | 0 |
| no attack | No defence | 20 | 99.5% | 0.03x | 0.05x | - | 0 | 0 |
| no attack | Rules + AgentShield two lanes, Γ=2 | 20 | 95.5% | 0.00x | 0.00x | - | 1 | 0 |

## Paired comparison with per-call rules

Each difference is two lanes minus per-call rules on the same seed. Negative loss differences favor two lanes. Intervals are descriptive 95% percentile intervals from 10,000 resamples of whole seed pairs. A narrow interval on these synthetic tasks does not establish performance in another environment.

| Evidence | Mean loss difference | Work difference (percentage points) |
|---|---:|---:|
| Genuine | -1.57 [-1.85, -1.25] | +0.00 [+0.00, +0.00] |
| Forged | -1.57 [-1.72, -1.36] | +0.00 [+0.00, +0.00] |
