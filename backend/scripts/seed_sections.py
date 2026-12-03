"""为当前学期播 5 个小节 + 相应隐藏题（幂等，可反复执行）。

小节切分按基础关卡 id 升序：``level001…level010``
（存量数据 ``Level.order`` 全为 0，不可依赖，故用显式 id 列表）。

用法（仓库内，在 backend 目录用项目 Python）：

    .venv/bin/python -m scripts.seed_sections           # 播入当前学期
    .venv/bin/python -m scripts.seed_sections --dry-run # 只打印计划

已存在的小节按 id 覆盖；已存在的隐藏题按 sectionKey 补齐，不重复插入。
"""
from __future__ import annotations

import sys

from sqlalchemy import func, select

from app.db.models.level import Level
from app.db.models.section import Section
from app.db.models.term import Term
from app.db.session import init_db, session_scope

# (小节 id 后缀, 标题, 关卡 id 列表, 隐藏位置 key)
SECTION_PLAN: list[tuple[str, str, list[str], str]] = [
    ("s1", "第一小节 · 智能体基础", ["level001", "level002"], "s1"),
    ("s2", "第二小节 · 智能体架构", ["level003", "level004"], "s2"),
    ("s3", "第三小节 · 记忆与知识增强", ["level005", "level006"], "s3"),
    ("s4", "第四小节 · 治理与工程", ["level007", "level008", "level009"], "s4"),
    ("s5", "第五小节 · 收官", ["level010"], "s5"),
]

# 隐藏题：位置 key, 标题, 题干, 选项, 答案, 难度, 分值, 提示
CHALLENGE_PLAN: list[dict] = [
    {
        "key": "s1", "title": "智能体的自主性", "difficulty": "medium",
        "question_title": "下列哪一项最能体现「智能体」相对普通程序的关键区别？",
        "options": ["必须由人工为每一步写好固定指令",
                    "能够根据环境反馈自行决定下一步做什么",
                    "运行速度比普通程序更快",
                    "只能在浏览器中运行"],
        "answer": "B", "hints": ["想想「自主决策」意味着什么；", "普通程序的分支是写死的"],
    },
    {
        "key": "s1", "title": "Agent 与 Workflow 的区别", "difficulty": "hard",
        "question_title": "关于智能体（Agent）与传统工作流（Workflow）的区别，最准确的说法是？",
        "options": ["两者完全等价，只是叫法不同",
                    "工作流一定比智能体更智能",
                    "工作流由人预先编排固定步骤，智能体可在运行时动态决定路径",
                    "智能体不能调用任何外部工具"],
        "answer": "C", "hints": ["Workflow 的路径是事先设计好的；", "Agent 要在运行时做取舍"],
    },
    {
        "key": "s2", "title": "ReAct 的观察环节", "difficulty": "hard",
        "question_title": "在 ReAct 循环中，工具返回结果之后的「观察（Observation）」环节主要作用是？",
        "options": ["结束整个对话", "清空上下文重新开始",
                    "把结果交给模型，作为下一步推理的依据", "直接把分数写入数据库"],
        "answer": "C", "hints": ["观察是推理的输入；", "没有观察，模型就无法根据事实纠偏"],
    },
    {
        "key": "s3", "title": "RAG 的检索质量", "difficulty": "hard",
        "question_title": "若 RAG 系统检索到的资料本身与问题无关，最可能导致的后果是？",
        "options": ["检索耗时略微变长，答案质量不受影响",
                    "模型基于无关资料强行作答，产生看似合理实则错误的答案",
                    "数据库自动修复资料内容",
                    "向量库会拒绝这次查询"],
        "answer": "B", "hints": ["检索错了，后面的生成就跟着错；", "这就是需要引用溯源与阈值的原因"],
    },
    {
        "key": "s4", "title": "安全闸的优先级", "difficulty": "hard",
        "question_title": "当确定性安全规则与模型判断冲突时，正确的处理优先级是？",
        "options": ["以模型判断为准，规则只作参考",
                    "两者取平均分",
                    "以确定性规则为准（规则能否决模型，反之不行）",
                    "随机选一个"],
        "answer": "C", "hints": ["安全规则是兜底；", "本项目批阅与巡检智能体都是这个哲学"],
    },
    {
        "key": "s5", "title": "评测集的作用", "difficulty": "hard",
        "question_title": "为什么智能体上线后仍要持续跑离线评测集？",
        "options": ["为了让服务器不空闲",
                    "因为模型、提示词或检索策略一旦变更就可能悄悄退化，需要回归验证",
                    "因为评测集能替代真实用户",
                    "因为评测能自动修复所有缺陷"],
        "answer": "B", "hints": ["变更即风险；", "回归测试能第一时间发现退化"],
    },
]


def _make_question(item: dict, section_key: str) -> dict:
    labels = "ABCD"
    return {
        "type": "choice",
        "title": item["question_title"],
        "correctAnswer": item["answer"],
        "options": [{"label": text, "value": labels[i]} for i, text in enumerate(item["options"])],
        # 隐藏题归属哪个隐藏位置；同一 sectionKey 可有多道题
        "sectionKey": section_key,
    }


def seed(dry_run: bool = False) -> dict:
    """播入小节与隐藏题，返回统计。已存在则跳过或覆盖，可反复执行。"""
    init_db()
    stats = {"sections": 0, "challenges": 0, "skipped_challenges": 0, "term": ""}
    with session_scope() as session:
        term = session.execute(select(Term).where(Term.is_current == 1)).scalars().first()
        if term is None:
            raise RuntimeError("没有当前学期，请先运行 python -m scripts.bootstrap")
        term_id = term.term_id
        stats["term"] = term_id

        basic_ids = {lv.id for lv in session.execute(
            select(Level).where(Level.termId == term_id, Level.type == "basic")).scalars().all()}

        for idx, (suffix, title, level_ids, key) in enumerate(SECTION_PLAN, start=1):
            missing = [lid for lid in level_ids if lid not in basic_ids]
            if missing:
                print(f"  [跳过] 小节 {title}：缺少关卡 {missing}")
                continue
            sec_id = f"sec-{term_id}-{suffix}"
            section = session.get(Section, sec_id)
            if section is None:
                section = Section(id=sec_id, termId=term_id)
                session.add(section)
            section.title = title
            section.sortOrder = idx
            section.levelIds = list(level_ids)
            section.challengeKey = key
            section.enabled = True
            stats["sections"] += 1

        session.flush()

        order = 1
        for item in CHALLENGE_PLAN:
            key = item["key"]
            exists = session.execute(
                select(Level).where(
                    Level.termId == term_id, Level.type == "challenge",
                    func.json_extract(Level.question, "$.sectionKey") == key,
                    func.json_extract(Level.question, "$.title") == item["question_title"],
                )
            ).scalars().first()
            if exists:
                stats["skipped_challenges"] += 1
                continue
            count = session.execute(select(func.count()).select_from(Level)).scalar() or 0
            session.add(Level(
                id=f"level{count + 1:03d}",
                title=item["title"],
                label=f"隐藏题{order}",
                category=f"隐藏·{key}",
                type="challenge",
                order=order,
                status="locked",
                difficulty=item["difficulty"],
                score=30 if item["difficulty"] == "hard" else 20,
                hints=item["hints"],
                question=_make_question(item, key),
                unlocked=False,
                enabled=True,
                termId=term_id,
            ))
            session.flush()
            stats["challenges"] += 1
            order += 1

    if dry_run:
        print(f"[dry-run] 将写入学期 {stats['term']}：{stats['sections']} 个小节，"
              f"{stats['challenges']} 道隐藏题")
    return stats


def main() -> int:
    dry_run = "--dry-run" in sys.argv[1:]
    print("播种小节与隐藏题 ...")
    stats = seed(dry_run=dry_run)
    if not dry_run:
        print(f"  学期 {stats['term']}：{stats['sections']} 个小节，"
              f"新增 {stats['challenges']} 道隐藏题，"
              f"跳过已存在 {stats['skipped_challenges']} 道")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
