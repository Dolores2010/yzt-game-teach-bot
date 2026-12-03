"""ORM 数据访问辅助：供 RAG / 路由复用的薄封装。

替代原 session.py 中的裸 SQL 数据操作函数（ensure_user / save_qa_record 等）。
"""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models.qa import PlazaAnswer, PlazaQuestion, QaRecord
from app.db.models.user import User


def ensure_user(session: Session, user_id: str, username: str | None = None) -> None:
    """Require an existing account for persisted user activity."""
    if session.get(User, user_id):
        return
    raise ValueError("用户不存在")


def save_qa_record(session: Session, user_id: str, question: str, answer: str,
                   sources: list[dict[str, Any]] | str,
                   status: str = "auto_answered", term_id: str | None = None) -> int:
    """保存问答记录。sources 可为 list 或 JSON 字符串，返回记录 id。

    status：auto_answered 自动回答 / forwarded 流转教师 / resolved 教师已解答。
    """
    sources_json: list[dict[str, Any]] | None
    if isinstance(sources, str):
        try:
            sources_json = json.loads(sources)
        except (json.JSONDecodeError, TypeError):
            sources_json = None
    else:
        sources_json = sources
    rec = QaRecord(userId=user_id, question=question, answer=answer,
                   sources=sources_json, status=status, termId=term_id)
    session.add(rec)
    session.flush()
    return rec.id


def list_qa_records(session: Session, user_id: str | None = None,
                    status: str | None = None, page: int = 1, page_size: int = 20,
                    term_id: str | None = None) -> dict:
    """分页查询问答记录。user_id 为空则不限（教师查 forwarded 用）。"""
    stmt = select(QaRecord)
    if user_id:
        stmt = stmt.where(QaRecord.userId == user_id)
    if status:
        stmt = stmt.where(QaRecord.status == status)
    if term_id:
        stmt = stmt.where(QaRecord.termId == term_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
    rows = session.execute(
        stmt.order_by(QaRecord.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    return {"total": total, "page": page, "page_size": page_size,
            "list": [r.to_dict() for r in rows]}


def resolve_qa_record(session: Session, record_id: int, answer: str) -> bool:
    """教师解答流转问题：写 answer，置 status=resolved。返回是否找到记录。"""
    rec = session.get(QaRecord, record_id)
    if not rec:
        return False
    rec.answer = answer
    rec.status = "resolved"
    return True


# ============================ 求助广场 ============================
def create_question(session: Session, user_id: str, title: str, content: str,
                    term_id: str | None = None) -> dict:
    """发布求助广场问题，归属指定学期。"""
    ensure_user(session, user_id)
    q = PlazaQuestion(userId=user_id, title=title, content=content, termId=term_id)
    session.add(q)
    session.flush()
    return q.to_dict(0)


def list_questions(session: Session, status: str | None, page: int, page_size: int,
                   term_id: str | None = None) -> dict:
    """分页查询求助广场问题，``term_id`` 非空时只返回该学期的问题。"""
    stmt = select(PlazaQuestion)
    if status:
        stmt = stmt.where(PlazaQuestion.status == status)
    if term_id:
        stmt = stmt.where(PlazaQuestion.termId == term_id)
    total = session.execute(select(func.count()).select_from(stmt.subquery())).scalar() or 0
    rows = session.execute(
        stmt.order_by(PlazaQuestion.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).scalars().all()
    items = []
    for q in rows:
        cnt = session.execute(
            select(func.count()).where(PlazaAnswer.questionId == q.id)
        ).scalar() or 0
        items.append(q.to_dict(cnt))
    return {"total": total, "page": page, "page_size": page_size, "items": items}


def get_question_with_answers(session: Session, question_id: int) -> dict | None:
    q = session.get(PlazaQuestion, question_id)
    if not q:
        return None
    answers = session.execute(
        select(PlazaAnswer).where(PlazaAnswer.questionId == question_id)
        .order_by(PlazaAnswer.isAccepted.desc(), PlazaAnswer.id)
    ).scalars().all()
    data = q.to_dict()
    data["answers"] = [a.to_dict() for a in answers]
    return data


def create_answer(session: Session, question_id: int, user_id: str, content: str) -> dict | None:
    if not session.get(PlazaQuestion, question_id):
        return None
    ensure_user(session, user_id)
    a = PlazaAnswer(questionId=question_id, userId=user_id, content=content)
    session.add(a)
    session.flush()
    return a.to_dict()


def accept_answer(session: Session, answer_id: int) -> dict | None:
    """采纳回答：标记 + 问题置 resolved + 回答者互助积分 +1。返回结果 dict。"""
    ans = session.get(PlazaAnswer, answer_id)
    if not ans:
        return None
    if ans.isAccepted:
        return {"answer_id": ans.id, "answerer_id": ans.userId,
                "question_id": ans.questionId, "already_accepted": True}
    ans.isAccepted = 1
    q = session.get(PlazaQuestion, ans.questionId)
    if q:
        q.status = "resolved"
        q.acceptedAnswerId = ans.id
    return {"answer_id": ans.id, "answerer_id": ans.userId,
            "question_id": ans.questionId, "already_accepted": False}


def get_user_help_score(session: Session, user_id: str) -> int | None:
    """获取用户互助积分（采纳数）。"""
    return session.execute(
        select(func.count()).where(PlazaAnswer.userId == user_id, PlazaAnswer.isAccepted == 1)
    ).scalar()
