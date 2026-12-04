#!/usr/bin/env python3
"""Does auto-compaction hurt results? Local text statistics only, no model calls.

1. Re-explaining: for each compaction, compare the user's messages in the K calls
   before vs the K calls after: length, and repeat rate = share of the message's
   character n-grams the user already typed earlier in the same session.
   Paired by compaction, bootstrap CI on the mean difference.
2. Corrections by context size: share of user messages with correction words,
   bucketed by the context size at that moment.
3. Re-reads: Read calls after a compaction on files already read before it.
Reads user message text locally to compute the statistics; prints only aggregates.
"""
import argparse, datetime as dt, glob, json, math, os, random, re, statistics as st

CORR = re.compile(r"不对|错了|搞错|又错|你又|不是这样|不是我要|我不是说|我说过|之前说过|说了多少次|怎么又|忘了|漏了|别再|为什么没|没按"
                  r"|that's wrong|not what i|i said|i told you|again\?|you forgot|interrupted by user", re.I)

def text_of(m):
    c = m.get("content")
    if isinstance(c, list):
        if any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c): return None
        c = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    if not isinstance(c, str): return None
    c = re.sub(r"<system-reminder>.*?</system-reminder>", "", c, flags=re.S)
    if c.lstrip().startswith("<") or len(c.strip()) < 4: return None
    return c

def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--projects", default=os.path.expanduser("~/.claude/projects"))
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--window", type=int, default=30, help="calls before/after a compaction")
    p.add_argument("--ngram", type=int, default=6, help="6 suits Chinese; use 12-15 for English")
    p.add_argument("--seed", type=int, default=7)
    a = p.parse_args(); random.seed(a.seed); K, N = a.window, a.ngram
    grams = lambda s: (lambda t: {t[i:i+N] for i in range(len(t) - N + 1)})(re.sub(r"\s+", "", s))
    cutoff = dt.datetime.now().timestamp() - a.days * 86400
    paired, buckets, reread = [], {}, [0, 0, 0]   # reread: after-compaction reads, of which repeats, compactions
    silent = 0
    for f in glob.glob(os.path.join(a.projects, "*", "*.jsonl")):
        try:
            if os.path.getmtime(f) < cutoff: continue
            lines = open(f, errors="ignore")
        except OSError:
            continue
        ev, calls, ctx = [], 0, None
        for line in lines:
            try: o = json.loads(line)
            except ValueError: continue
            if o.get("type") == "system" and o.get("subtype") == "compact_boundary":
                ev.append((calls, "C", None)); continue
            if o.get("isSidechain") or o.get("isCompactSummary") or o.get("isMeta"): continue
            m = o.get("message") or {}
            if o.get("type") == "assistant" and m.get("usage"):
                u = m["usage"]; calls += 1
                ctx = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0) + u.get("cache_read_input_tokens", 0)
                for x in m.get("content") or []:
                    if isinstance(x, dict) and x.get("type") == "tool_use" and x.get("name") == "Read":
                        ev.append((calls, "R", (x.get("input") or {}).get("file_path")))
                continue
            if o.get("type") == "user":
                t = text_of(m)
                if t:
                    ev.append((calls, "U", t))
                    if ctx is not None:
                        b = min(int(ctx / 50_000) * 50, 450)
                        n, h = buckets.get(b, (0, 0)); buckets[b] = (n + 1, h + bool(CORR.search(t[:400])))
        comps = [c for c, k, _ in ev if k == "C"]
        if not comps: continue
        seen, win, read_before = set(), {c: ([], []) for c in comps}, set()
        last_c = None
        for c, k, x in ev:
            if k == "C":
                last_c = c; reread[2] += 1; continue
            if k == "R" and x:
                if last_c is not None and c <= last_c + K:
                    reread[0] += 1; reread[1] += x in read_before
                read_before.add(x); continue
            if k != "U": continue
            g = grams(x); r = len(g & seen) / len(g) if g else 0; seen |= g
            if len(g) < 5: continue
            for cc in comps:
                if cc - K <= c < cc: win[cc][0].append((len(x), r))
                elif cc <= c < cc + K: win[cc][1].append((len(x), r))
        for cc, (bef, aft) in win.items():
            if bef and aft: paired.append((bef, aft))
            elif not aft: silent += 1

    print("# 压缩对效果的影响（本地统计，不调用模型）\n")
    total = len(paired) + silent
    print(f"## 1. 压缩后要不要重新交代背景\n压缩 {total} 次，其中压缩后 {a.window} 次调用内你没说话的 {silent} 次"
          f"（多是自动运行，丢细节只能从结果里看）；前后都说了话、可配对的 {len(paired)} 次。")
    if len(paired) >= 10:
        for name, i, fmt in (("消息长度（字）", 0, "{:.0f}"), ("重复早先说过的内容比例", 1, "{:.1%}")):
            d = [st.mean(x[i] for x in aft) - st.mean(x[i] for x in bef) for bef, aft in paired]
            bs = sorted(st.mean(random.choice(d) for _ in d) for _ in range(1000))
            b = st.mean(st.mean(x[i] for x in bef) for bef, _ in paired); af = st.mean(st.mean(x[i] for x in aft) for _, aft in paired)
            print(f"- {name}：压缩前 {fmt.format(b)}，压缩后 {fmt.format(af)}，差值 95% 区间 [{fmt.format(bs[25])}, {fmt.format(bs[974])}]")
        print("区间整体大于 0 才说明压缩后要多交代；跨过 0 就是测不出差别。")
    else:
        print("- 可配对样本不足 10 次，不下结论。")
    print("\n## 2. 纠正率随上下文长度\n| 当时上下文 | 你的消息 | 含纠正字样 | 比例 ± 95% |\n|---|---|---|---|")
    for b in sorted(buckets):
        n, h = buckets[b]; q = h / n
        print(f"| {b}k{'+' if b == 450 else '–' + str(b + 50) + 'k'} | {n} | {h} | {q:.1%} ± {1.96 * math.sqrt(q * (1 - q) / n):.1%} |")
    print("\n## 3. 压缩后重读文件")
    if reread[0]:
        print(f"压缩后 {a.window} 次调用内读文件 {reread[0]} 次，其中 {reread[1]} 次（{reread[1]/reread[0]:.0%}）是压缩前读过的。"
              f"平均每次压缩重读 {reread[1]/max(1, reread[2]):.1f} 个文件。")
    print("\n局限：关键词和文本重复只是代理指标；长会话多是方向已定的执行任务，天然少纠正，会让长上下文显得更好。")

if __name__ == "__main__":
    main()
