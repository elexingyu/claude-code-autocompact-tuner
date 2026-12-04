---
name: autocompact-tuner
description: Find the token-cheapest auto-compact threshold (CLAUDE_CODE_AUTO_COMPACT_WINDOW) from the user's own Claude Code transcripts, and check whether compaction hurts results. Use when asked what auto-compact threshold or context window to set, or "压缩阈值设多少 / 上下文窗口设多大最省额度".
---

# Auto-compact threshold tuner

The optimal threshold differs per person: it depends on how fast context grows per call, the fixed overhead at session start, and how often the cache expires between calls. Compute it from the user's own transcripts rather than reusing someone else's number. Reply in the user's language.

## Steps

1. Read the current setting: `echo $CLAUDE_CODE_AUTO_COMPACT_WINDOW`, plus `env` in `~/.claude/settings.json` and the project's `.claude/settings.json`. Ask the user to run `/context` once and note the total capacity (model limit) and the `Autocompact buffer`.
2. Run the cost model (about half a minute; reads only token usage and timestamps, never message text):
   ```bash
   python3 ~/.claude/skills/autocompact-tuner/scripts/autocompact_tuner.py \
     --current <current window> --buffer <buffer> --max-window <model limit>
   ```
   `--model opus` restricts to one model; `--days` sets the range; `--lang en|zh` sets output language. Done when the output shows "Recommended CLAUDE_CODE_AUTO_COMPACT_WINDOW = …" with a confidence interval.
3. Run the quality check (about 10 seconds, no model calls; reads the user's message text locally and prints only aggregates): `python3 ~/.claude/skills/autocompact-tuner/scripts/quality_check.py`. It covers whether the user re-explains context after compactions (paired before/after comparison of length and repeat rate), whether corrections rise with context size, and file re-reads after compaction.
4. Report: the recommended value, the within-2% range, how much the current setting costs over the optimum, and the sensitivity result. State two limits: subscription quota weights are not published, so API price ratios stand in; rework from details lost in compaction is not modelled, so users with long tasks can take the upper end of the range. If the quality check shows more re-explaining after compaction (interval entirely above 0), also lean to the upper end.
5. With the user's agreement, write the value to `env.CLAUDE_CODE_AUTO_COMPACT_WINDOW` in the settings file they choose; it applies to new sessions, and `/context` confirms the capacity.

With fewer than 30 sessions or almost no compactions, the result is unstable: say so and lean on the EOQ closed form.

For "how is it computed", read [references/method.md](references/method.md).
