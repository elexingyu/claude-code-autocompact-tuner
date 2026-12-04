#!/usr/bin/env python3
"""Estimate the auto-compact threshold that minimises token cost, from your own
Claude Code transcripts. Reads only usage numbers and timestamps, never message text.

Model: each call re-reads the whole context (cache read), new content is written to
cache, output is paid once; reaching the threshold triggers a compaction (read all,
write a summary, rebuild the cache, read some files back). Costs are weighted by API
price ratios relative to plain input tokens. Two estimates:
  1. EOQ closed form (inventory model): x* = sqrt(2 * g * K / h).
  2. Replay of every real session under each threshold, with a session bootstrap for
     confidence intervals.
Standard library only.
"""
import argparse, datetime as dt, glob, json, math, os, random, statistics as st, sys

def parse_args():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--projects", default=os.path.expanduser("~/.claude/projects"), help="transcript root")
    p.add_argument("--days", type=int, default=30, help="use sessions modified in the last N days")
    p.add_argument("--model", default="", help="only calls whose model id contains this, e.g. opus")
    p.add_argument("--current", type=int, default=0, help="your current CLAUDE_CODE_AUTO_COMPACT_WINDOW")
    p.add_argument("--max-window", type=int, default=1_000_000, help="model context window cap")
    p.add_argument("--buffer", type=int, default=33_000, help="window minus trigger point (Autocompact buffer in /context)")
    p.add_argument("--w-read", type=float, default=0.1, help="cache read weight")
    p.add_argument("--w-write", type=float, default=0, help="cache write weight; 0 = detect from TTL (5m 1.25, 1h 2.0)")
    p.add_argument("--w-out", type=float, default=5.0, help="output weight")
    p.add_argument("--ttl", type=int, default=0, help="cache TTL seconds; 0 = detect")
    p.add_argument("--post-calls", type=int, default=40, help="calls after a compaction counted as read-back window")
    p.add_argument("--boot", type=int, default=300, help="bootstrap resamples")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--lang", choices=["auto", "en", "zh"], default="auto", help="output language; auto follows LANG")
    return p.parse_args()

def pick_lang(choice):
    if choice != "auto": return choice
    env = (os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "").lower()
    return "zh" if env.startswith("zh") else "en"

def load_sessions(a):
    cutoff = dt.datetime.now().timestamp() - a.days * 86400
    sessions, ttl1h, ttl5m = [], 0, 0
    for f in glob.glob(os.path.join(a.projects, "*", "*.jsonl")):  # main threads only, subagents live in subfolders
        try:
            if os.path.getmtime(f) < cutoff: continue
            lines = open(f, errors="ignore")
        except OSError:
            continue
        calls, seen, mark = [], set(), False
        for line in lines:
            if '"usage"' not in line and "compact_boundary" not in line: continue
            try: o = json.loads(line)
            except ValueError: continue
            if o.get("type") == "system" and o.get("subtype") == "compact_boundary":
                mark = True; continue
            m = o.get("message") or {}; u = m.get("usage")
            if o.get("type") != "assistant" or not u or o.get("isSidechain"): continue
            if a.model and a.model not in (m.get("model") or ""): continue
            key = m.get("id") or o.get("requestId")
            if key in seen: continue
            seen.add(key)
            cc = u.get("cache_creation") or {}
            ttl1h += cc.get("ephemeral_1h_input_tokens", 0); ttl5m += cc.get("ephemeral_5m_input_tokens", 0)
            ctx = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
            try: t = dt.datetime.fromisoformat(o["timestamp"].replace("Z", "+00:00")).timestamp()
            except (KeyError, ValueError): continue
            calls.append((t, ctx, u.get("output_tokens", 0), mark)); mark = False
        if len(calls) >= 2: sessions.append(calls)
    return sessions, ttl1h, ttl5m

def build(sessions):
    """Per session: start context F, list of steps (delta, gap, out, since_compaction)."""
    out, posts, firsts = [], [], []
    for calls in sessions:
        firsts.append(calls[0][1])
        steps, since = [], 10**9
        for prev, cur in zip(calls, calls[1:]):
            if cur[3]:
                posts.append(cur[1]); since = 0; continue  # growth across a compaction is unknown
            since += 1
            d = cur[1] - prev[1]
            if d < -0.5 * prev[1] or d > 300_000: continue  # /clear, resume or outlier
            steps.append((d, cur[0] - prev[0], cur[2], since))
        out.append((calls[0][1], steps))
    return out, posts, firsts

def simulate(F, steps, T, S, r, w):
    wr, ww, wo, ttl = w
    ctx, cost, comps, n = F, wo * 0, 0, 0
    for d, gap, o, _ in steps:
        prev = ctx; ctx = max(F, ctx + d); n += 1
        if ctx >= T:
            cost += wr * prev + wo * S          # summarise the full conversation
            ctx = F + S + r; comps += 1
            cost += ww * ctx                     # rebuild the cache from scratch
        elif gap > ttl:
            cost += ww * ctx                     # cache expired, whole prefix re-written
        else:
            cost += wr * prev + ww * max(0, ctx - prev)
        cost += wo * o
    return cost, comps, n

def main():
    a = parse_args()
    sessions, t1h, t5m = load_sessions(a)
    if not sessions: sys.exit("no transcripts found; check --projects / --days")
    ttl = a.ttl or (3600 if t1h >= t5m else 300)
    ww = a.w_write or (2.0 if ttl >= 3600 else 1.25)
    w = (a.w_read, ww, a.w_out, ttl)
    data, posts, firsts = build(sessions)
    deltas = [s[0] for _, steps in data for s in steps]
    n_calls = len(deltas)
    g = st.mean(deltas)
    F = st.median(firsts)
    S = max(5_000, st.median(posts) - F) if len(posts) >= 5 else 20_000
    early = [s[0] for _, steps in data for s in steps if s[3] <= a.post_calls]
    late = [s[0] for _, steps in data for s in steps if s[3] > a.post_calls]
    r = max(0.0, (st.mean(early) - st.mean(late)) * a.post_calls) if len(early) > 200 and late else 0.0
    B = F + S + r

    # 1. EOQ closed form: holding cost h = w_read per token per call, order cost K per compaction.
    K = a.w_out * S + ww * B
    x_eoq = math.sqrt(2 * g * K / a.w_read)
    T_eoq = B + x_eoq

    # 2. Replay grid + bootstrap over sessions.
    hi = min(a.max_window - a.buffer, 1_000_000)
    starts = sorted(Fs for Fs, _ in data)
    floor = starts[int(0.9 * (len(starts) - 1))] + S + r + 30_000  # 90% of sessions keep room after a compaction
    grid = list(range(int(floor + 9_999) // 10_000 * 10_000, hi + 1, 10_000))
    cur_T = a.current - a.buffer if a.current else None
    if cur_T and cur_T not in grid and grid[0] <= cur_T <= hi: grid = sorted(grid + [cur_T])
    per = [[simulate(Fs, steps, T, S, r, w) for T in grid] for Fs, steps in data]
    tot = lambda idx: [sum(per[i][j][0] for i in idx) for j in range(len(grid))]
    base = tot(range(len(per)))
    calls_total = sum(per[i][0][2] for i in range(len(per)))
    j_best = min(range(len(grid)), key=base.__getitem__)
    random.seed(a.seed)
    boots = []
    for _ in range(a.boot):
        idx = [random.randrange(len(per)) for _ in per]
        c = tot(idx); boots.append(grid[min(range(len(grid)), key=c.__getitem__)])
    boots.sort()
    lo, hi90 = boots[int(0.05 * len(boots))], boots[int(0.95 * len(boots)) - 1]
    band = [grid[j] for j in range(len(grid)) if base[j] <= base[j_best] * 1.02]
    long_sessions = sum(1 for i in range(len(per)) if per[i][0][1] > 0)

    k = lambda x: f"{x/1000:.0f}k"
    zh = pick_lang(a.lang) == "zh"
    L = lambda c, e: c if zh else e
    print(L("# 自动压缩阈值测算\n", "# Auto-compact threshold report\n"))
    print(L(f"数据：最近 {a.days} 天 {len(data)} 个会话、{n_calls} 次调用；在最低阈值下会被压缩的会话 {long_sessions} 个。",
            f"Data: last {a.days} days, {len(data)} sessions, {n_calls} calls; {long_sessions} sessions would compact at the lowest threshold."))
    print(L(f"缓存 TTL 识别为 {ttl//60} 分钟，权重：缓存读 {a.w_read}、缓存写 {ww}、输出 {a.w_out}（相对普通输入）。\n",
            f"Cache TTL detected: {ttl//60} min. Weights vs plain input: cache read {a.w_read}, cache write {ww}, output {a.w_out}.\n"))
    print(L("## 量出来的参数", "## Measured parameters"))
    print(L(f"- 每次调用上下文平均增长 g = {g:,.0f}（中位数 {st.median(deltas):,.0f}，按均值算才是长期平均成本）",
            f"- Context growth per call g = {g:,.0f} mean (median {st.median(deltas):,.0f}; the mean drives long-run cost)"))
    print(L(f"- 会话起点 F = {k(F)}；压缩摘要 S ≈ {k(S)}（{len(posts)} 次压缩）；压缩后读回 r ≈ {k(r)}",
            f"- Session start F = {k(F)}; summary S ≈ {k(S)} ({len(posts)} compactions); read-back after compaction r ≈ {k(r)}"))
    print(L(f"- 压缩后起点 B = F+S+r ≈ {k(B)}\n", f"- Post-compaction start B = F+S+r ≈ {k(B)}\n"))
    print(L("## 结论", "## Result"))
    print(L(f"- 回放最优触发点：{k(grid[j_best])}，90% 置信区间 {k(lo)}–{k(hi90)}",
            f"- Replay-optimal trigger point: {k(grid[j_best])}, 90% CI {k(lo)}–{k(hi90)}"))
    print(L(f"- 比最优多耗不超过 2% 的范围：{k(min(band))}–{k(max(band))}",
            f"- Within 2% of optimal: {k(min(band))}–{k(max(band))}"))
    print(L(f"- EOQ 闭式解：{k(T_eoq)}（假设每次增长恒定、会话无限长，作交叉验证）",
            f"- EOQ closed form: {k(T_eoq)} (constant growth, endless sessions; a cross-check)"))
    rec = round((grid[j_best] + a.buffer) / 10_000) * 10_000
    print(L(f"- **建议 CLAUDE_CODE_AUTO_COMPACT_WINDOW = {rec}**（触发点 + 预留 {k(a.buffer)}）\n",
            f"- **Recommended CLAUDE_CODE_AUTO_COMPACT_WINDOW = {rec}** (trigger point + {k(a.buffer)} buffer)\n"))
    print(L("## 各阈值对比（窗口 = 触发点 + 预留）", "## Thresholds compared (window = trigger point + buffer)"))
    print(L("| 窗口 | 触发点 | 平均每次调用等价 token | 比最优多耗 | 压缩次数 |",
            "| Window | Trigger | Equiv. tokens per call | Extra vs optimal | Compactions |"))
    print("|---|---|---|---|---|")
    top = max(500_000, (cur_T or 0) + 50_000)
    show = sorted({grid[j_best]} | {t for t in grid if t % 50_000 == 0 and t <= top} | ({cur_T} & set(grid)))
    for T in show:
        j = grid.index(T)
        comps = sum(per[i][j][1] for i in range(len(per)))
        mark = L(" ← 当前", " ← current") if T == cur_T else (L(" ← 最优", " ← optimal") if j == j_best else "")
        print(f"| {k(T + a.buffer)} | {k(T)} | {base[j]/calls_total/1000:.1f}k | +{(base[j]/base[j_best]-1)*100:.1f}% | {comps}{mark} |")
    print(L("\n## 敏感性：缓存读权重变化时的最优触发点", "\n## Sensitivity: optimal trigger point vs cache-read weight"))
    for wr in (a.w_read / 2, a.w_read, a.w_read * 2):
        c = [sum(simulate(Fs, st_, T, S, r, (wr, ww, a.w_out, ttl))[0] for Fs, st_ in data) for T in grid]
        print(f"- {L('缓存读', 'cache read')} = {wr:g} → {k(grid[min(range(len(grid)), key=c.__getitem__)])}")
    print(L("\n没算进去：压缩丢细节导致做错或返工多出来的调用次数；订阅额度的真实计费权重未公开，这里用 API 价格比例代替。",
            "\nNot modelled: extra work caused by details lost in compaction. Subscription quota weights are not published; API price ratios stand in."))

if __name__ == "__main__":
    main()
