# autocompact-tuner：算出你自己最省 token 的 Claude Code 自动压缩阈值

Claude Code 可以用环境变量 `CLAUDE_CODE_AUTO_COMPACT_WINDOW` 调整自动压缩的时机。设大了，会话后半段每次调用都要重读很长的上下文，额度掉得快；设小了，压缩太频繁，每次压缩都要读全文、写摘要、重建缓存，还容易丢细节。

最优值因人而异，取决于你每次调用上下文涨多快、开局固定开销多大、多久不操作缓存就过期。这个 skill 用**你自己的本地历史记录**算出你的最优值，并检查压缩对效果有没有影响。

- 只用 Python 标准库，不联网，不调用模型，不额外花 token。
- 成本测算只读 token 用量和时间戳；效果检查在本地读你的消息文字做比对，只输出汇总数字。

## 安装

```bash
git clone https://github.com/elexingyu/claude-code-autocompact-tuner ~/.claude/skills/autocompact-tuner
```

然后在 Claude Code 里问"自动压缩阈值设多少最省"，或输入 `/autocompact-tuner`。

也可以直接跑脚本：

```bash
python3 ~/.claude/skills/autocompact-tuner/scripts/autocompact_tuner.py --current 300000
python3 ~/.claude/skills/autocompact-tuner/scripts/quality_check.py
```

`--current` 填你现在的设置。`--buffer`（默认 33000）和 `--max-window` 按 `/context` 里的 `Autocompact buffer` 和总容量填。`--help` 看全部参数。

## 用了什么方法

1. **运筹学：经济订货批量（EOQ）**。把上下文看成库存：每次调用重读上下文是持有成本，压缩一次是订货成本。最优触发点 T\* = B + √(2gK/h)。这个模型还说明最优点附近很平：比最优高 30% 只多耗约 3.5%，低 30% 多耗约 6%，所以拿不准时宁高勿低。
2. **回放模拟**：把每个历史会话的真实增长、调用间隔、输出量，在每个候选阈值下逐次重演，处理忽大忽小的增长、涨不到阈值的短会话、缓存过期。
3. **统计**：增长用均值（长期成本由期望决定）；压缩后读回量用前后差分估计；按会话 bootstrap 给出最优值的置信区间；对计费权重做敏感性分析。
4. **效果检查**：同一次压缩前后配对比较你的消息长度和"重复早先说过的内容"的比例，看压缩后是否要重新交代背景；再看纠正率是否随上下文变长而升高。

公式推导见 [references/method.md](references/method.md)。

## 示例结果（一位重度用户，30 天、约 17 万次调用）

| 窗口 | 比最优多耗 |
|---|---|
| 约 21 万（最优） | 0% |
| 30 万 | +7% |
| 50 万 | +46% |

效果检查：压缩后消息更短、重复更少，没看到要重新交代背景的迹象；90% 的压缩发生在无人值守的自动运行中。你的数字会不一样，请自己跑。

## 局限

- 订阅额度的真实计费权重没有公开，这里用 API 价格比例（缓存读 ×0.1、缓存写 ×1.25 或 ×2、输出 ×5）代替，并给出敏感性结果。
- 压缩丢细节导致做错、返工的成本无法换算成 token；关键词和文本重复只是效果的代理指标。

## English

A Claude Code skill that finds the token-cheapest `CLAUDE_CODE_AUTO_COMPACT_WINDOW` from your own local transcripts, using an EOQ (economic order quantity) model, per-session replay and bootstrap confidence intervals, plus a check of whether compaction makes you re-explain context. Standard-library Python, offline, no model calls. Install with the `git clone` line above; for English transcripts run `quality_check.py --ngram 14`.

## License

MIT
