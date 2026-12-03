"""一键生成评测报告：批阅一致性 + 检索命中 + 巡检误报，写入 docs/eval-report.md。

三个评测各自独立、互不依赖：

- :mod:`scripts.eval_grading` 读真实数据库里的 ``code_submissions``；
- :mod:`scripts.eval_rag` 用临时向量库跑自建语料，不碰教学数据；
- :mod:`scripts.eval_patrol` 用合成快照跑检测器，不连数据库。

报告刻意把**局限性**写在正文里而不是脚注里——「教师复核样本天然偏向 AI 出错
的部分」「本地哈希向量是效果下限」这些结论如果藏着，数字会被误读成更强的证据。

用法：``python -m scripts.eval_report``
"""
from __future__ import annotations

import platform
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPORT_PATH = BACKEND_DIR.parent / "docs" / "eval-report.md"


def _pct(value: float | None) -> str:
    """把 0~1 的比例格式化成百分比，缺失显示「—」。"""
    return "—" if value is None else f"{value * 100:.1f}%"


def _num(value: Any, digits: int = 3) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _grading_section(result: dict[str, Any]) -> list[str]:
    lines = [
        "## 一、批阅智能体：自动定分是否可信",
        "",
        f"样本：智能体评过的代码提交 **{result['total']}** 份"
        f"（学期：{'、'.join(result['terms']) or '—'}）。",
        "",
        "| 指标 | 数值 | 含义 |",
        "| --- | --- | --- |",
        f"| 自动定分份数 | {result['autoCount']} | 无红旗且置信度达标的才自动定分 |",
        f"| 其中教师未改动 | {result['autoKeptCount']} | 自动定分被默认接受 |",
        f"| 其中被教师改动 | {result['autoOverriddenCount']} | 自动定分判错 |",
        f"| 自动定分错误率 | {_pct(result['autoErrorRate'])} | 被改动数 ÷ 自动定分数 |",
        f"| 流转人工份数 | {result['needsReviewCount']} | 命中安全闸或置信度不足 |",
        f"| 流转率 | {_pct(result['reviewRate'])} | 流转人工数 ÷ 全部样本 |",
        f"| 智能体失败份数 | {result['failedCount']} | LLM 不可用 / 解析失败，**不给分** |",
        f"| 平均置信度 | {_num(result['meanConfidence'])} | 智能体自评置信度均值 |",
        "",
        "教师复核对照（唯一有意义的对照样本，按满分归一化后跨题可比）：",
        "",
        "| 指标 | 数值 |",
        "| --- | --- |",
        f"| 对照样本数 | {result['pairs']} |",
        f"| 归一化 MAE | {_num(result['mae'], 4)} |",
        f"| 完全一致率 | {_pct(result['exactMatch'])} |",
        f"| 误差 ≤ 满分 10% 占比 | {_pct(result['within10'])} |",
        "",
    ]
    demo = result.get("demoSamples") or 0
    if result["total"] and demo == result["total"]:
        lines += [
            f"> **数据来源**：全部 {demo} 份样本来自 `python -m scripts.seed_demo` "
            "播入的演示数据（构造的智能体结论与教师复核意见）。"
            "接入真实学期后重跑本报告即可替换为真实数字，口径不变。", ""]
    if result["total"] == 0:
        lines += ["> 当前数据库没有智能体评过的提交。先运行 "
                  "`python -m scripts.seed_demo` 生成演示数据，"
                  "或在真实教学环境积累批阅记录后重跑本报告。", ""]
    else:
        lines += [
            "> **口径说明**：教师改动过的提交天然集中在 AI 判错的样本上"
            "（判对的不需要改），因此上表的 MAE 是**保守上限**，而不是无偏估计。"
            "真实水平只会更好。", "",
        ]
    return lines


def _rag_section(result: dict[str, Any]) -> list[str]:
    lines = [
        "## 二、课堂小助手：检索命中与无资料区分",
        "",
        f"语料：{len(result['documents'])} 篇自建课程文档（{result['chunks']} 个切片），"
        f"嵌入后端 `{result['backend']}`。",
        "",
        "| 指标 | 可答问题 | 无答问题 |",
        "| --- | --- | --- |",
        f"| 题数 | {result['answerable']} | {result['unanswerable']} |",
        f"| Top-1 命中 | {_pct(result['top1Rate'])} | — |",
        f"| Top-1 随机基线 | {_pct(result['top1Baseline'])} | — |",
        f"| Top-3 命中 | {_pct(result['top3Rate'])} | — |",
        f"| MRR | {_num(result['mrr'])} | — |",
        f"| 切片内容命中关键词 | {_pct(result['keywordRate'])} | — |",
        f"| 最高相似度均值 | {_num(result['answerableScore'])} | "
        f"{_num(result['unanswerableScore'])} |",
        "",
    ]
    missed = [r for r in result["rows"] if r["answerable"] and r["rank"] != 1]
    if missed:
        lines += ["Top-1 未命中的问题：", ""]
        lines += [f"- {r['question']}（期望 `{r['expectedDoc']}`，实得 "
                  f"{'、'.join(r['docs']) or '无结果'}）" for r in missed]
        lines.append("")
    lines += [
        "> **口径说明**：`local` 后端的字符 n-gram 哈希向量是**效果下限**"
        "（保证断网可用），它不具备语义泛化能力——问题用词与资料用词不一致时"
        "会失手。生产环境默认 `auto`，优先走网关 `bge-m3` 语义向量，"
        "命中率应显著高于本表。", "",
    ]
    return lines


def _patrol_section(result: dict[str, Any]) -> list[str]:
    lines = [
        "## 三、每日巡检：检测器精确率与召回率",
        "",
        f"标注场景 **{result['total']}** 个，整场判定完全一致 "
        f"**{result['exact']}/{result['total']}**"
        f"（{_pct(result['exactRate'])}）。",
        "",
        "| 异常类型 | TP | FP | FN | 精确率 | 召回率 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for m in result["metrics"]:
        if m["tp"] + m["fp"] + m["fn"] == 0:
            continue
        lines.append(f"| `{m['kind']}` | {m['tp']} | {m['fp']} | {m['fn']} | "
                     f"{_pct(m['precision'])} | {_pct(m['recall'])} |")
    micro = result["micro"]
    lines += [
        f"| **微平均** | {micro['tp']} | {micro['fp']} | {micro['fn']} | "
        f"{_pct(micro['precision'])} | {_pct(micro['recall'])} |",
        "",
        "### 场景明细",
        "",
        "| 场景 | 期望命中 | 实得 | 判定 |",
        "| --- | --- | --- | --- |",
    ]
    for row in result["cases"]:
        lines.append(f"| {row['name']} | {'、'.join(row['expected']) or '无'} | "
                     f"{'、'.join(row['got']) or '无'} | "
                     f"{'一致' if row['exact'] else '偏差'} |")
    lines += [
        "",
        "> **口径说明**：标注集为**合成快照**（按阈值边界构造），用于验证"
        "「阈值是否按设计生效」，不等于真实学情分布下的准确率。真实环境中的"
        "误报率仍需用线上运行记录回归校准。", "",
    ]
    return lines


def build_report(grading: dict[str, Any], rag: dict[str, Any],
                 patrol: dict[str, Any]) -> str:
    """把三个评测结果拼成 Markdown 报告。"""
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    head = [
        "# 元·智体 智能体评测报告",
        "",
        f"生成时间：{now}　·　Python {platform.python_version()}　·　"
        f"平台 {platform.system()}",
        "",
        "本报告由 `python -m scripts.eval_report` 自动生成，"
        "三个评测全部可离线复现：批阅对照读数据库、检索评测用临时向量库、"
        "巡检评测用合成快照——**任何一条都不需要联网，也不上传学生数据**。",
        "",
        "复现命令：",
        "",
        "```bash",
        "python -m scripts.eval_grading   # 批阅一致性",
        "python -m scripts.eval_rag       # 检索命中（--remote 可切网关向量）",
        "python -m scripts.eval_patrol    # 巡检检测器",
        "python -m scripts.eval_report    # 汇总为本报告",
        "```",
        "",
    ]
    tail = [
        "## 四、这些数字不证明什么",
        "",
        "- **批阅 MAE 是上限**：对照样本只包含被教师改过的提交，天然偏向 AI 出错的部分。",
        "- **检索命中只衡量检索**：检索到不等于答得好，生成质量仍依赖网关模型，未在此量化。",
        "- **巡检标注集是合成的**：它证明阈值按设计生效，不证明线上误报率足够低。",
        "- **样本量决定可信度**：批阅样本不足 30 份时，一致率会剧烈波动，"
        "应结合真实学期数据重跑。",
        "",
        "## 五、如何让这些数字持续可信",
        "",
        "1. 评测集入库版本控制（本报告的语料与标注已随代码提交），每次改动"
        "提示词、检索策略或检测阈值后重跑，看是否退化；",
        "2. 教师每次改分都是新的对照样本，样本量随时间自然增长；",
        "3. 巡检上线后，教师对异常的「忽略 / 处理」反馈可作为误报率的外部校准信号。",
        "",
    ]
    return "\n".join(head + _grading_section(grading) + _rag_section(rag)
                     + _patrol_section(patrol) + tail)


def main() -> int:
    from scripts import eval_grading, eval_patrol, eval_rag

    print("→ 批阅一致性 …")
    grading = eval_grading.evaluate()
    print("→ 巡检检测器 …")
    patrol = eval_patrol.evaluate()
    print("→ 检索命中（最后跑，它会临时改写向量库配置）…")
    rag = eval_rag.evaluate("local")

    report = build_report(grading, rag, patrol)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print(f"\n报告已写入 {REPORT_PATH}")
    print(f"  批阅：{grading['total']} 份样本，对照 {grading['pairs']} 份，"
          f"MAE={grading['mae']}")
    print(f"  检索：Top-1 {_pct(rag['top1Rate'])}，Top-3 {_pct(rag['top3Rate'])}")
    print(f"  巡检：整场一致 {patrol['exact']}/{patrol['total']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
