---
name: autocompact-tuner
description: 用自己的 Claude Code 历史记录测算最省 token 的自动压缩阈值（CLAUDE_CODE_AUTO_COMPACT_WINDOW）。用户问"压缩阈值设多少""上下文窗口设多大最省额度""autocompact 调多少"时用。Also for "what auto-compact threshold / context window should I set to save tokens".
---

# 自动压缩阈值测算

最优阈值因人而异：取决于每次调用上下文涨多快、开局固定开销多大、空闲多久缓存过期。所以每个人用自己的记录算，不照搬别人的数字。

## 步骤

1. 读用户当前设置：`echo $CLAUDE_CODE_AUTO_COMPACT_WINDOW`，以及 `~/.claude/settings.json` 和项目 `.claude/settings.json` 的 `env`。请用户跑一次 `/context`，记下两个数：总容量（模型上限）和 `Autocompact buffer`（预留）。
2. 运行脚本（约半分钟，只读 token 用量和时间戳，不读对话内容）：
   ```bash
   python3 ~/.claude/skills/autocompact-tuner/scripts/autocompact_tuner.py \
     --current <当前窗口> --buffer <预留> --max-window <模型上限>
   ```
   只看某个模型加 `--model opus`；换时间范围用 `--days`。完成标准：输出里有"建议 CLAUDE_CODE_AUTO_COMPACT_WINDOW = …"和置信区间。
3. 跑效果检查（约 10 秒，不调用模型；会在本地读用户消息文字做比对，只输出汇总数）：`python3 ~/.claude/skills/autocompact-tuner/scripts/quality_check.py`，英文用户加 `--ngram 14`。它看三件事：压缩后用户是否要重新交代背景（前后配对比较消息长度和重复率）、纠正率是否随上下文变长而升高、压缩后重读文件多少。
4. 向用户汇报：建议值、2% 以内的近似最优范围、当前设置比最优多耗多少、敏感性结果。说明两点局限：订阅额度的计费权重没公开，用的是 API 价格比例；压缩丢细节造成的返工没算进去，长任务多的人可以取近似最优范围的上沿。效果检查若显示压缩后要多交代（区间整体大于 0），也往上沿取。
5. 用户同意后，把建议值写进他选的 settings 文件的 `env.CLAUDE_CODE_AUTO_COMPACT_WINDOW`，提醒新会话才生效、用 `/context` 核对总容量。

会话数少于 30 个或几乎没有压缩记录时，结果不稳，照实告诉用户，以 EOQ 闭式解为主参考。

方法和公式见 [references/method.md](references/method.md)，用户问"怎么算的"时读。
