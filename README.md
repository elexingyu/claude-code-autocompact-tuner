# autocompact-tuner: find your token-cheapest Claude Code auto-compact threshold

English | [中文](README.zh-CN.md)

Claude Code lets you move the auto-compact point with the `CLAUDE_CODE_AUTO_COMPACT_WINDOW` environment variable. Set it too high and every call late in a session re-reads a huge context, draining your quota. Set it too low and you compact too often: each compaction reads the whole conversation, writes a summary, rebuilds the cache, and may drop details.

The best value is personal: it depends on how fast your context grows per call, your fixed overhead at session start, and how often your cache expires. This skill computes your optimum from **your own local transcripts**, and checks whether compaction is hurting your results.

- Standard-library Python. Offline. No model calls, so it costs no tokens.
- The cost model reads only token usage and timestamps. The quality check reads your message text locally and prints only aggregates.

## Install

```bash
git clone https://github.com/elexingyu/claude-code-autocompact-tuner ~/.claude/skills/autocompact-tuner
```

Then ask Claude Code "what auto-compact threshold should I use to save tokens?", or type `/autocompact-tuner`.

Or run the scripts directly:

```bash
python3 ~/.claude/skills/autocompact-tuner/scripts/autocompact_tuner.py --current 300000
python3 ~/.claude/skills/autocompact-tuner/scripts/quality_check.py
```

`--current` is your current setting. Set `--buffer` (default 33000) and `--max-window` from `Autocompact buffer` and total capacity in `/context`. Output follows your system language; force it with `--lang en`. See `--help` for everything else.

## How it works

1. **Operations research: economic order quantity (EOQ).** Treat context as inventory: re-reading it on every call is the holding cost, and a compaction is the ordering cost. The optimal trigger point is T\* = B + √(2gK/h). The same model shows the optimum is flat: 30% above it costs only ~3.5% more, 30% below ~6% more, so when in doubt, err high.
2. **Replay simulation.** Every historical session is replayed call by call under each candidate threshold, with its real growth, idle gaps and output, so lumpy growth, short sessions that never reach the threshold, and cache expiry are all handled.
3. **Statistics.** Growth uses the mean (long-run cost follows the expectation); read-back after compaction is estimated by a before/after difference; a session-level bootstrap gives a confidence interval for the optimum; a sensitivity check varies the pricing weights.
4. **Quality check.** Your messages before and after each compaction are paired to see whether you have to re-explain context (length, and the share repeating what you said earlier). Correction rate is also tracked against context size.

Derivation: [references/method.md](references/method.md).

## Example (one heavy user, 30 days, ~170k calls)

| Window | Extra cost vs optimal |
|---|---|
| ~210k (optimal) | 0% |
| 300k | +7% |
| 500k | +46% |

Quality check: after compactions, messages were shorter with no sign of re-explaining context, and 90% of compactions happened during unattended autonomous runs. Your numbers will differ, so run it yourself.

## Limits

- Subscription quota weights are not published. API price ratios stand in (cache read ×0.1, cache write ×1.25 or ×2, output ×5), with a sensitivity check.
- Rework caused by details lost in compaction cannot be converted to tokens; keywords and text overlap are only proxies for quality.

## License

MIT
