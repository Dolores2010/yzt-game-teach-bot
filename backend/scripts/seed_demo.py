"""一键播种演示数据：让「智能体自主发现问题」这件事在 5 分钟内看得见。

播入内容（全部 ``demo-`` 前缀，可随时用 ``--reset`` 清掉）：

- 学期：沿用系统当前学期，没有则创建 ``2025-2026-2``；
- 班级：``软件1班``（刻意构造异常）、``软件2班``（健康对照）；
- 账号：每班 20 名学生（学号即用户名）各配 1 名任课教师，密码统一 ``123456``；
- 关卡：5 个基础关（第 5 关为代码题，带评分要点）+ 3 个隐藏挑战；
- 学情：第 4 关全班「提交率 80% → 30%」且 6 人重试尖峰、第 5 关代码低分、
  2 名学生彻底落后——四类异常一次凑齐，另有 19 份带智能体结论的代码提交
  供批阅评测使用。

**幂等**：重复执行只会补齐缺失的账号/关卡，不会重复写入尝试事件与提交。
时间基准全部取当前时刻往前推，因此任何时候播种都能被「近 7 天」窗口检出。

用法：
    python -m scripts.seed_demo            # 播种
    python -m scripts.seed_demo --reset    # 先清空本脚本播过的数据再播种
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import delete, func, select

from app.core.security import hash_password
from app.db.models.course import ClassInfo, TeamMember
from app.db.models.grading import CodeSubmission
from app.db.models.level import Level, LevelAttempt, LevelProgress
from app.db.models.term import Term, TermEnrollment
from app.db.models.user import User
from app.db.session import init_db, session_scope
from app.services import patrol_detect
from app.services.patrol_scan import load_snapshot, utcnow
from scripts import demo_data as D

DAY = timedelta(days=1)
C1, C2 = "demo-c1", "demo-c2"
TERM_FALLBACK = "2025-2026-2"
DEMO_PREFIX = "demo-"


# ----------------------------- 基础数据 -----------------------------
def _ensure_term(session) -> str:
    """取当前学期；空库时直接建一个（演示不要求先跑 bootstrap）。"""
    term = session.execute(select(Term).where(Term.is_current == 1)).scalars().first()
    if term is not None:
        return term.term_id
    year = TERM_FALLBACK[:9]
    session.add(Term(term_id=TERM_FALLBACK, academic_year=year, semester=2,
                     name=f"{year}学年 第二学期", is_current=1, status="active",
                     created_at=datetime.now().isoformat(timespec="seconds")))
    session.flush()
    return TERM_FALLBACK


def _ensure_account(session, *, user_id: str, username: str, real_name: str,
                    role: str, password_hash: str, class_id: str | None = None,
                    class_name: str | None = None) -> str:
    """建账号（已存在则复用），返回 user_id。"""
    user = session.get(User, user_id)
    if user is None:
        user = User(id=user_id, username=username, realName=real_name, role=role,
                    passwordHash=password_hash, classId=class_id,
                    className=class_name, status="active")
        session.add(user)
        session.flush()
    return user.id


def _ensure_team_member(session, term_id: str, user: User, class_ids: list[str],
                        class_names: list[str]) -> None:
    """写/更新某个学期的教师团队成员记录（学生数由接口实时聚合，此处只占位）。"""
    row = session.execute(select(TeamMember).where(
        TeamMember.userId == user.id, TeamMember.termId == term_id)).scalars().first()
    if row is None:
        row = TeamMember(userId=user.id, termId=term_id)
        session.add(row)
    row.realName, row.username, row.role = user.realName, user.username, user.role
    row.email = f"{user.username}@example.edu.cn"
    row.classIds, row.classNames = class_ids, class_names
    row.studentCount = len(class_ids) * D.STUDENTS_PER_CLASS
    row.status = "active"


def _ensure_students(session, term_id: str, class_id: str, class_name: str,
                     prefix: str, password_hash: str) -> list[str]:
    """按「学号即用户名」建班，返回学生 id 列表。"""
    ids: list[str] = []
    for index in range(1, D.STUDENTS_PER_CLASS + 1):
        user_id = f"{class_id}-s{index:02d}"
        username = f"{prefix}{index:02d}"
        _ensure_account(session, user_id=user_id, username=username,
                        real_name=f"{class_name[:2]}学生{index:02d}", role="student",
                        password_hash=password_hash, class_id=class_id,
                        class_name=class_name)
        enrolled = session.execute(select(TermEnrollment).where(
            TermEnrollment.user_id == user_id,
            TermEnrollment.term_id == term_id)).scalars().first()
        if enrolled is None:
            session.add(TermEnrollment(
                user_id=user_id, term_id=term_id, class_id=class_id,
                class_name=class_name, status="active",
                created_at=datetime.now().isoformat(timespec="seconds")))
        ids.append(user_id)
    return ids


def _ensure_levels(session, term_id: str) -> None:
    """写入演示关卡（已存在则跳过，不覆盖教师手工改过的配置）。"""
    for order, item in enumerate(D.LEVELS, start=1):
        if session.get(Level, item["id"]) is not None:
            continue
        session.add(Level(
            id=item["id"], title=item["title"], label=item["label"],
            category=item["category"], type="basic", order=order, status="active",
            difficulty=item["difficulty"], score=item["score"], hints=item["hints"],
            question=item["question"], unlocked=False, enabled=True, termId=term_id,
        ))
    for order, item in enumerate(D.CHALLENGES, start=1):
        if session.get(Level, item["id"]) is not None:
            continue
        session.add(Level(
            id=item["id"], title=item["title"], label=item["label"],
            category=item["category"], type="challenge", order=order, status="locked",
            difficulty=item["difficulty"], score=item["score"], hints=item["hints"],
            question=item["question"], unlocked=False, enabled=True, termId=term_id,
        ))
    session.flush()


# ----------------------------- 学情写入 -----------------------------
def _add_progress(session, uid: str, level: dict, term_id: str, *,
                  completed_at: datetime | None, attempts: int = 1,
                  score: int | None = None) -> None:
    status = "completed" if completed_at else "active"
    session.add(LevelProgress(
        userId=uid, levelId=level["id"], termId=term_id, status=status,
        score=level["score"] if score is None and completed_at else (score or 0),
        maxScore=level["score"], attempts=attempts, completedAt=completed_at,
    ))


def _add_attempt(session, uid: str, level: dict, term_id: str, at: datetime, *,
                 correct: bool | None = True, answer: str | None = None) -> None:
    qtype = str(level["question"].get("type") or "choice")
    session.add(LevelAttempt(
        userId=uid, levelId=level["id"], termId=term_id, questionType=qtype,
        correct=None if qtype == "code" else correct,
        answer=None if qtype == "code" else (answer or ""), createdAt=at,
    ))


def _add_submission(session, sid: str, student: User, level: dict, term_id: str,
                    at: datetime, *, ai_score: int, final: int, action: str,
                    graded_by: str, code: str) -> None:
    """写入一份代码提交，含智能体结论与决策轨迹（教师端面板直接消费）。"""
    trace = {"steps": [
        {"step": 1, "tool": "fetch_rubric",
         "observation": f"关卡配置中读到 {len(level['question']['rubric'])} 条评分要点",
         "detail": level["question"]["rubric"], "elapsedMs": 3},
        {"step": 2, "tool": "static_check",
         "observation": "语言推断为 python；语法解析通过；有效代码 7 行",
         "detail": {"language": "python", "syntaxOk": True, "lineCount": 7},
         "elapsedMs": 6},
        {"step": 3, "tool": "llm_judge",
         "observation": "按 3 条要点逐项评分，合计与工具观察一致",
         "detail": {"totalScore": ai_score}, "elapsedMs": 1420},
        {"step": 4, "tool": "decide", "observation": "决策已落库",
         "detail": {"action": action}, "elapsedMs": 0},
    ], "decision": {"action": action, "confidence": 0.82, "redFlags": []}}
    session.add(CodeSubmission(
        id=sid, studentId=student.id, studentName=student.realName,
        levelId=level["id"], levelLabel=level["label"], levelCategory=level["category"],
        questionTitle=str(level["question"]["title"]), maxScore=level["score"],
        status="graded", score=final, comment="教师复核意见：注意边界条件。",
        submittedAt=at, code=code, termId=term_id,
        aiScore=ai_score, aiConfidence=0.82, aiAction=action,
        aiComment="空输入未单独处理，排序键缺少字典序兜底。",
        aiTrace=json.dumps(trace, ensure_ascii=False), aiGradedAt=at + timedelta(hours=1),        gradedBy=graded_by,
    ))


def _seed_class1(session, term_id: str, students: list[str]) -> None:
    """刻意构造异常的班级：第 4 关下滑 + 尖峰、第 5 关代码低分、2 人落后。"""
    now = utcnow()
    old, prev, recent = now - 22 * DAY, now - 10 * DAY, now - 2 * DAY
    by_id = {item["id"]: item for item in D.LEVELS}
    lv = [by_id[i] for i in ("demo-lv01", "demo-lv02", "demo-lv03", "demo-lv04", "demo-lv05")]

    for index, uid in enumerate(students, start=1):
        if index >= 19:            # 两名学生完全没有学习记录
            continue
        for level in lv[:3]:       # 前 3 关：全班早已完成
            _add_progress(session, uid, level, term_id, completed_at=old)
            _add_attempt(session, uid, level, term_id, old,
                         correct=True, answer=str(level["question"]["correctAnswer"]))
        lv4 = lv[3]
        if index <= 10:            # 10 人在上一窗口过了第 4 关
            _add_progress(session, uid, lv4, term_id, completed_at=prev)
            _add_attempt(session, uid, lv4, term_id, prev, correct=True, answer="A")
        elif index <= 16:          # 6 人上一窗口答错、最近窗口又答错 3 次
            _add_progress(session, uid, lv4, term_id, completed_at=None, attempts=4)
            _add_attempt(session, uid, lv4, term_id, prev, correct=False, answer="C")
            for minute in range(3):
                _add_attempt(session, uid, lv4, term_id,
                             recent + timedelta(minutes=minute), correct=False, answer="C")
        else:                      # 2 人很早完成第 4 关（构成「老关卡」干扰项）
            _add_progress(session, uid, lv4, term_id, completed_at=old)
            _add_attempt(session, uid, lv4, term_id, old, correct=True, answer="A")

    # 第 5 关（代码题）：近 2 天 7 人提交，6 份只有 10 分
    lv5 = lv[4]
    for index in range(7):
        student = session.get(User, students[index])
        score = 10 if index < 6 else 28
        _add_attempt(session, students[index], lv5, term_id, recent)
        _add_progress(session, students[index], lv5, term_id,
                      completed_at=recent, score=score)
        _add_submission(session, f"demo-sub-c1-{index + 1:02d}", student, lv5, term_id,
                        recent, ai_score=score, final=score, action="auto_graded",
                        graded_by="ai", code=D.CODE_NAIVE if score == 10 else D.CODE_GOOD)


def _seed_class2(session, term_id: str, students: list[str]) -> None:
    """健康对照班：全员完成全部关卡，且早于窗口，不产生任何异常。"""
    now = utcnow()
    old = now - 22 * DAY
    by_id = {item["id"]: item for item in D.LEVELS}
    lv = [by_id[i] for i in ("demo-lv01", "demo-lv02", "demo-lv03", "demo-lv04", "demo-lv05")]

    for index, uid in enumerate(students, start=1):
        for level in lv[:4]:
            _add_progress(session, uid, level, term_id, completed_at=old)
        _add_progress(session, uid, lv[4], term_id, completed_at=old, score=25)

    # 批阅对照样本：8 份教师复核 + 4 份自动定分原样保留（时间早于巡检窗口）
    lv5 = lv[4]
    for index, (ai_score, teacher_score, action) in enumerate(D.GRADING_SAMPLES):
        student = session.get(User, students[index])
        _add_submission(session, f"demo-sub-c2-{index + 1:02d}", student, lv5, term_id,
                        old + timedelta(days=1), ai_score=ai_score, final=teacher_score,
                        action=action, graded_by="teacher", code=D.CODE_NAIVE)
    for index, score in enumerate(D.GRADING_KEPT):
        student = session.get(User, students[len(D.GRADING_SAMPLES) + index])
        _add_submission(session, f"demo-sub-c2-{index + 9:02d}", student, lv5, term_id,
                        old + timedelta(days=1), ai_score=score, final=score,
                        action="auto_graded", graded_by="ai", code=D.CODE_GOOD)


# ----------------------------- 编排 -----------------------------
def _reset(session, term_id: str) -> None:
    """清空本脚本播过的一切（只动 ``demo-`` 前缀的对象）。"""
    demo_ids = [item["id"] for item in D.LEVELS + D.CHALLENGES]
    session.execute(delete(CodeSubmission).where(CodeSubmission.id.like("demo-sub-%")))
    session.execute(delete(LevelAttempt).where(LevelAttempt.levelId.in_(demo_ids)))
    session.execute(delete(LevelProgress).where(LevelProgress.levelId.in_(demo_ids)))
    session.execute(delete(Level).where(Level.id.in_(demo_ids)))
    session.execute(delete(TermEnrollment).where(TermEnrollment.class_id.in_([C1, C2])))
    session.execute(delete(TeamMember).where(TeamMember.userId.like(f"{DEMO_PREFIX}%")))
    session.execute(delete(User).where(User.id.like(f"{DEMO_PREFIX}%")))


def seed(reset: bool = False) -> dict:
    """播种演示数据，返回统计。可反复执行。"""
    init_db()
    stats = {"term": "", "students": 0, "levels": 0, "activity": False, "findings": 0}
    password_hash = hash_password(D.DEFAULT_PASSWORD)
    with session_scope() as session:
        term_id = _ensure_term(session)
        stats["term"] = term_id
        if reset:
            _reset(session, term_id)

        for cid, cname, prefix in ((C1, "软件1班", "2023" + "01"),
                                   (C2, "软件2班", "2023" + "02")):
            if session.get(ClassInfo, cid) is None:
                session.add(ClassInfo(classId=cid, className=cname, termId=term_id))
            session.flush()

        has_leader = session.execute(select(func.count()).select_from(User).where(
            User.role == "leader")).scalar() or 0
        if not has_leader:
            leader = _ensure_account(
                session, user_id="demo-leader", username="leader-demo",
                real_name="课程组长", role="leader", password_hash=password_hash)
            _ensure_team_member(session, term_id, session.get(User, leader), [], [])

        _ensure_levels(session, term_id)
        stats["levels"] = len(D.LEVELS) + len(D.CHALLENGES)

        class1 = _ensure_students(session, term_id, C1, "软件1班", "2023" + "01", password_hash)
        class2 = _ensure_students(session, term_id, C2, "软件2班", "2023" + "02", password_hash)
        stats["students"] = len(class1) + len(class2)

        for uid, username, real_name, cid, cname in (
            ("demo-teach-1", "teacher1", "张老师", C1, "软件1班"),
            ("demo-teach-2", "teacher2", "李老师", C2, "软件2班"),
        ):
            _ensure_account(session, user_id=uid, username=username, real_name=real_name,
                            role="teacher", password_hash=password_hash)
            _ensure_team_member(session, term_id, session.get(User, uid), [cid], [cname])

        already = session.execute(select(func.count()).select_from(LevelAttempt).where(
            LevelAttempt.termId == term_id,
            LevelAttempt.levelId.like(f"{DEMO_PREFIX}lv%"))).scalar() or 0
        if already == 0:
            _seed_class1(session, term_id, class1)
            _seed_class2(session, term_id, class2)
            stats["activity"] = True
        session.flush()

    stats["findings"] = report(stats["term"])
    return stats


def report(term_id: str) -> int:
    """用真实的检测器跑一遍刚播的数据，把「智能体会看到什么」直接打出来。"""
    with session_scope() as session:
        snapshot = load_snapshot(session, term_id, {C1, C2})
    findings = patrol_detect.detect(snapshot)
    print(f"\n巡检检测器在演示数据上的判定（{len(findings)} 条）：")
    for item in findings:
        print(f"  [{item['severity']:7}] {item['kind']:<17} {item['title']}")
    return len(findings)


def main() -> int:
    reset = "--reset" in sys.argv[1:]
    print("播种演示数据 ...")
    stats = seed(reset=reset)
    print(f"\n学期 {stats['term']}：{stats['students']} 名学生、{stats['levels']} 个关卡"
          f"{'，已写入学情' if stats['activity'] else '，学情已存在（跳过写入）'}")
    print("\n登录账号（密码均为 123456）：")
    print("  组长  leader-demo      教师  teacher1 / teacher2")
    print("  学生  20230101 ~ 20230120（软件1班）、20230201 ~ 20230220（软件2班）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
