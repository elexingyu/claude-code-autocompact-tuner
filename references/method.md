# Method

[中文](method.zh-CN.md)

## Cost unit

Every call is priced in "equivalent input tokens": cache read ×0.1, cache write ×1.25 (5-minute TTL) or ×2 (1-hour TTL), output ×5. These are API price ratios; how subscription quota is metered is not published, so the script also runs a sensitivity check. The optimal threshold depends only on the ratios, not on absolute prices.

## 1. Operations research: economic order quantity (EOQ)

Treat the context as inventory:
- Context grows by g tokens per call on average (the demand rate).
- Every call re-reads the whole context, so the holding cost per token per call is h = the cache-read weight.
- At trigger point T the conversation is compacted and restarts at B = F + S + r (session start + summary + files read back). One compaction costs K = output weight × S + cache-write weight × B: the ordering cost.

A cycle of x = T − B holds x/g calls with an average context of B + x/2. By the renewal-reward theorem, long-run cost per call = cycle cost / calls per cycle:

  c(x) = h·B + h·x/2 + h·g + g·K/x

Setting the derivative to zero gives x* = √(2gK/h), so T* = B + √(2gK/h): the EOQ formula Q* = √(2DS/H).

EOQ is flat near the optimum: variable cost ratio = (ρ + 1/ρ)/2 with ρ = x/x*. A threshold 30% above the optimum costs only about 3.5% more; 30% below costs about 6% more. So when unsure, err high, and a range is more useful than a point.

g is a mean, not a median: long-run cost follows the expectation, and growth per call is heavy-tailed (the occasional large file read).

## 2. Replay simulation

EOQ assumes constant growth and endless sessions. Real growth is lumpy and many sessions end before reaching any threshold. So the script replays each historical session call by call (its real growth, idle gaps and output) under every candidate threshold: accumulate from the session start, compact at T with the costs above, re-write the whole cache when an idle gap exceeds the cache TTL, sum over sessions, and take the threshold with the lowest total.

## 3. Statistics: estimation and confidence intervals

- S (summary size) = median context of the first call after a compaction − median session start.
- r (read-back after compaction) by difference: mean growth over the first 40 calls after a compaction minus mean growth afterwards, times 40.
- Confidence interval: resample sessions with replacement (bootstrap), recompute the optimal T each time, take the 5th–95th percentile. Sessions, not calls, are resampled because calls within a session are correlated.

## 4. Quality check

- Re-explaining: for each compaction, pair your messages in the 30 calls before with those in the 30 calls after; compare length and the share of character n-grams you already typed earlier in the session (6-grams for CJK text, 14-grams otherwise). Bootstrap CI on the paired difference.
- Corrections by context size: share of your messages containing correction phrases, bucketed by context size at the time.

## Limits

- The replay assumes the work itself doesn't change with the threshold. In reality lower thresholds compact more often, and the rework from lost detail grows; r only captures the file read-back part.
- Subagent transcripts are excluded: they have their own context and are not governed by this setting.
