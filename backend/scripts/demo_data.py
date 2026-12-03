"""演示数据定义：关卡、题目、代码样本与批阅对照样本。

与 :mod:`scripts.seed_demo` 分开，是为了让「数据长什么样」与「怎么写入」各自
可读：前者全是常量，后者全是事务与幂等判断。

场景设计（刻意构造，用于演示巡检与批阅智能体）：

- 第 4 关在全班身上演出「提交率 80% → 30%」，且 6 名学生人均重试 3 次；
- 第 5 关是代码题，近 7 天的 7 份提交里有 6 份只有 10/30；
- 两名学生完全没有学习记录 → 落后学生预警；
- 另一个班全员完成全部关卡 → 零异常，用于对照。
"""
from __future__ import annotations

STUDENTS_PER_CLASS = 20
DEFAULT_PASSWORD = "123456"

# 演示用的代码题模板与学生提交（内容真实可运行，便于教师端对比阅读）
CODE_TEMPLATE = '''def top_words(text: str, k: int) -> list[tuple[str, int]]:
    """返回出现次数最高的 k 个词，按次数降序。

    要求：
    1. 大小写不敏感，标点不计入单词；
    2. text 为空时返回空列表，不得抛异常；
    3. 次数相同时按词字典序升序。
    """
    # TODO: 在这里实现
    pass
'''

CODE_NAIVE = '''def top_words(text, k):
    counts = {}
    for w in text.split():
        counts[w] = counts.get(w, 0) + 1
    pairs = sorted(counts.items(), key=lambda item: -item[1])
    return pairs[:k]
'''

CODE_GOOD = '''import re
from collections import Counter


def top_words(text: str, k: int) -> list[tuple[str, int]]:
    if not text:
        return []
    words = re.findall(r"[a-z0-9]+", text.lower())
    counts = Counter(words)
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return ranked[:k]
'''

LEVELS: list[dict] = [
    {
        "id": "demo-lv01", "title": "智能体的定义", "label": "第 1 关",
        "category": "智能体基础", "difficulty": "easy", "score": 10,
        "hints": ["想想「谁决定下一步做什么」；", "普通程序的分支是预先写死的"],
        "question": {
            "type": "choice",
            "title": "下列哪一项最能体现智能体相对普通程序的关键区别？",
            "correctAnswer": "B",
            "options": [
                {"label": "必须由人工为每一步写好固定指令", "value": "A"},
                {"label": "能够根据环境反馈自行决定下一步做什么", "value": "B"},
                {"label": "运行速度比普通程序更快", "value": "C"},
                {"label": "只能在浏览器中运行", "value": "D"},
            ],
        },
    },
    {
        "id": "demo-lv02", "title": "智能体与工作流", "label": "第 2 关",
        "category": "智能体基础", "difficulty": "easy", "score": 10,
        "hints": ["关注「路径是谁定的」"],
        "question": {
            "type": "true-false",
            "title": "工作流由人预先编排固定步骤，而智能体可以在运行时动态决定路径。",
            "correctAnswer": "true",
        },
    },
    {
        "id": "demo-lv03", "title": "ReAct 循环", "label": "第 3 关",
        "category": "智能体架构", "difficulty": "medium", "score": 20,
        "hints": ["观察结果要回到模型；", "没有观察就只能凭上下文猜测"],
        "question": {
            "type": "choice",
            "title": "在 ReAct 循环中，工具返回结果之后的「观察」环节主要作用是？",
            "correctAnswer": "C",
            "options": [
                {"label": "结束整个对话", "value": "A"},
                {"label": "清空上下文重新开始", "value": "B"},
                {"label": "把结果交回模型，作为下一步推理的依据", "value": "C"},
                {"label": "直接把分数写入数据库", "value": "D"},
            ],
        },
    },
    {
        "id": "demo-lv04", "title": "提示词的角色设定", "label": "第 4 关",
        "category": "提示词工程", "difficulty": "medium", "score": 20,
        "hints": ["角色设定会收窄输出空间；", "还要写清回答依据的范围"],
        "question": {
            "type": "choice",
            "title": "在系统提示词里写明角色与依据范围，最主要的作用是？",
            "correctAnswer": "A",
            "options": [
                {"label": "收窄输出空间，降低模型编造的概率", "value": "A"},
                {"label": "让模型回答得更长", "value": "B"},
                {"label": "提高模型的推理速度", "value": "C"},
                {"label": "让模型自动调用所有工具", "value": "D"},
            ],
        },
    },
    {
        "id": "demo-lv05", "title": "代码题：统计高频词", "label": "第 5 关",
        "category": "工程实践", "difficulty": "hard", "score": 30,
        "hints": ["先做大小写归一；", "空输入必须单独处理；", "排序键要写全"],
        "question": {
            "type": "code",
            "title": "实现 top_words(text, k)，返回出现次数最高的 k 个词。",
            "codeTemplate": CODE_TEMPLATE,
            "rubric": [
                {"name": "正确解析输入并统计词频（大小写不敏感）", "maxScore": 10},
                {"name": "空输入与异常边界处理正确", "maxScore": 10},
                {"name": "排序规则与代码可读性合理", "maxScore": 10},
            ],
        },
    },
]

CHALLENGES: list[dict] = [
    {
        "id": "demo-ch01", "title": "隐藏题：安全闸的优先级", "label": "隐藏题1",
        "category": "隐藏·治理", "difficulty": "hard", "score": 30,
        "hints": ["安全规则是底线；", "规则能否决模型，反之不行"],
        "question": {
            "type": "choice",
            "title": "当确定性安全规则与模型判断冲突时，正确的处理优先级是？",
            "correctAnswer": "C",
            "options": [
                {"label": "以模型判断为准，规则只作参考", "value": "A"},
                {"label": "两者取平均", "value": "B"},
                {"label": "以确定性规则为准", "value": "C"},
                {"label": "随机选一个", "value": "D"},
            ],
        },
    },
    {
        "id": "demo-ch02", "title": "隐藏题：检索质量的上限", "label": "隐藏题2",
        "category": "隐藏·RAG", "difficulty": "hard", "score": 30,
        "hints": ["检索错了，生成就跟着错"],
        "question": {
            "type": "true-false",
            "title": "检索到的资料与问题无关时，模型仍可能给出看似合理实则错误的答案。",
            "correctAnswer": "true",
        },
    },
    {
        "id": "demo-ch03", "title": "隐藏题：评测集的作用", "label": "隐藏题3",
        "category": "隐藏·评测", "difficulty": "extreme", "score": 30,
        "hints": ["变更即风险；", "回归能第一时间发现退化"],
        "question": {
            "type": "choice",
            "title": "为什么智能体上线后仍要持续跑离线评测集？",
            "correctAnswer": "B",
            "options": [
                {"label": "为了让服务器不空闲", "value": "A"},
                {"label": "因为模型、提示词或检索策略变更后可能悄悄退化", "value": "B"},
                {"label": "因为评测集能替代真实用户", "value": "C"},
                {"label": "因为评测会自动修复缺陷", "value": "D"},
            ],
        },
    },
]

# 教师复核对照样本：(智能体给分, 教师最终分, 智能体当时动作)
# 前两条是「自动定分后被教师改过」，其余是「智能体主动流转教师后由教师定分」。
GRADING_SAMPLES: list[tuple[int, int, str]] = [
    (30, 24, "auto_graded"),
    (30, 27, "auto_graded"),
    (28, 30, "needs_review"),
    (26, 20, "needs_review"),
    (24, 28, "needs_review"),
    (29, 26, "needs_review"),
    (27, 27, "needs_review"),
    (25, 23, "needs_review"),
]

# 智能体无人改动、原样保留的样本（自动定分且教师未改）
GRADING_KEPT: list[int] = [29, 30, 28, 27]
