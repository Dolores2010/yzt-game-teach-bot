"""并发 / 多账号自检：真实 HTTP 服务 + 多线程同时请求。

脚本把 ``YZT_DATA_DIR`` 指向临时目录，**绝不触碰生产库**；关闭大模型、
巡检与批阅智能体，只验证并发链路本身。

覆盖场景：
1. 多账号同时登录（学生 / 教师 / 组长），JWT 互不覆盖；
2. 多账号并发读取（关卡列表、学情看板、学生名单）全部成功；
3. 同一学生双击提交同一关：进度只建一条、尝试次数准确累加；
4. 答对与答错并发提交：已完成状态不会被晚到的错误提交改回 active；
5. 同一学期并发批量导入同一学号：锁串行化后不产生重复账号。

用法：``python -m scripts.check_concurrency``
"""
from __future__ import annotations

import os
import shutil
import socket
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor

TMP_DIR = tempfile.mkdtemp(prefix="yzt_concurrency_")
os.environ["YZT_DATA_DIR"] = TMP_DIR
os.environ["PATROL_ENABLED"] = "false"
os.environ["GRADING_AI_ENABLED"] = "false"
os.environ["EMBEDDING_BACKEND"] = "local"
os.environ["CHAT_BACKEND"] = "local"
os.environ["AUTH_THREADS"] = "8"
os.environ["DB_POOL_SIZE"] = "20"
os.environ["DB_MAX_OVERFLOW"] = "20"

import httpx  # noqa: E402
import uvicorn  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from app.core.security import hash_password  # noqa: E402
from app.db.models.course import ClassInfo, TeamMember  # noqa: E402
from app.db.models.level import Level, LevelProgress  # noqa: E402
from app.db.models.term import Term, TermEnrollment  # noqa: E402
from app.db.models.user import User  # noqa: E402
from app.db.session import init_db, session_scope  # noqa: E402
from app.main import app  # noqa: E402

TERM = "2099-2100-2"
CLASS_ID = "c-concurrency"
CLASS_NAME = "软件 2099 班"
PASSWORD = "123456"
STUDENT_COUNT = 12
failures: list[str] = []


def expect(label: str, actual, want) -> None:
    flag = "PASS" if actual == want else "FAIL"
    if flag == "FAIL":
        failures.append(f"{label}: {actual!r} != {want!r}")
    print(f"{flag} | {label}")


def expect_true(label: str, cond: bool, detail="") -> None:
    flag = "PASS" if cond else "FAIL"
    if not cond:
        failures.append(f"{label}{(' — ' + str(detail)) if detail else ''}")
    print(f"{flag} | {label}")


def seed() -> None:
    """一个班 12 名学生 + 1 名教师 + 1 名组长 + 4 个选择关。"""
    pwd_hash = hash_password(PASSWORD)
    with session_scope() as db:
        db.add(Term(term_id=TERM, academic_year="2099-2100", semester=2,
                    name="2099-2100学年 第二学期", is_current=1, status="active",
                    created_at="2099-02-20T08:00:00"))
        db.add(ClassInfo(classId=CLASS_ID, className=CLASS_NAME, termId=TERM))
        db.add(User(id="t-concurrency", username="t_concurrency", realName="并发老师",
                    role="teacher", passwordHash=pwd_hash, status="active"))
        db.add(User(id="l-concurrency", username="l_concurrency", realName="并发组长",
                    role="leader", passwordHash=pwd_hash, status="active"))
        db.add(TeamMember(userId="t-concurrency", realName="并发老师",
                          username="t_concurrency", role="teacher",
                          classIds=[CLASS_ID], classNames=[CLASS_NAME],
                          status="active", termId=TERM))
        for i in range(1, STUDENT_COUNT + 1):
            uid = f"s-concurrency-{i}"
            db.add(User(id=uid, username=f"stu_concurrency_{i}",
                        realName=f"并发学生{i}", role="student",
                        passwordHash=pwd_hash, classId=CLASS_ID,
                        className=CLASS_NAME, status="active"))
            db.add(TermEnrollment(user_id=uid, term_id=TERM, class_id=CLASS_ID,
                                  class_name=CLASS_NAME, status="active",
                                  created_at="2099-02-20T08:00:00"))
        for i in range(1, 5):
            db.add(Level(
                id=f"lv-concurrency-{i}", title=f"并发测试第 {i} 关",
                label=f"第 {i} 关", category="基础", type="basic", order=i,
                difficulty="easy", score=10, hints=[],
                question={"type": "choice", "title": f"第 {i} 关题目",
                          "options": ["A", "B"], "correctAnswer": "A"},
                enabled=True, termId=TERM,
            ))
        db.flush()


def api(client: httpx.Client, method: str, path: str, token: str = "",
        term: str = TERM, **kwargs) -> dict:
    headers = dict(kwargs.pop("headers", {}))
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if term:
        headers["X-Term-Id"] = term
    resp = client.request(method, f"{BASE}{path}", headers=headers, **kwargs)
    if resp.status_code != 200:
        failures.append(f"{method} {path}: HTTP {resp.status_code}")
    return resp.json()


def login(username: str) -> tuple[str, dict]:
    with httpx.Client(timeout=30) as client:
        body = api(client, "POST", "/api/user/login",
                   json={"username": username, "password": PASSWORD})
    return username, body


init_db()
seed()

sock = socket.socket()
sock.bind(("127.0.0.1", 0))
PORT = sock.getsockname()[1]
sock.close()
BASE = f"http://127.0.0.1:{PORT}"

server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT,
                                       log_level="warning"))
thread = threading.Thread(target=server.run, daemon=True, name="yzt-check-server")
thread.start()
deadline = time.time() + 30
while not server.started and time.time() < deadline:
    time.sleep(0.05)
expect_true("测试服务已启动", server.started, f"port={PORT}")
print(f"临时数据目录：{TMP_DIR}\n")

try:
    usernames = ["t_concurrency", "l_concurrency"] + [
        f"stu_concurrency_{i}" for i in range(1, STUDENT_COUNT + 1)
    ]
    print("=== 1. 多账号同时登录 ===")
    with ThreadPoolExecutor(max_workers=len(usernames)) as pool:
        logins = dict(pool.map(login, usernames))
    expect("全部账号登录成功", sum(1 for b in logins.values() if b["code"] == 0),
           len(usernames))
    tokens = {u: b["data"]["token"] for u, b in logins.items() if b["code"] == 0}
    expect_true("每个账号拿到独立 token", len(set(tokens.values())) == len(tokens),
                f"{len(set(tokens.values()))}/{len(tokens)}")

    print("\n=== 2. 多账号并发读取 ===")
    reads = []
    for i in range(1, STUDENT_COUNT + 1):
        tok = tokens[f"stu_concurrency_{i}"]
        for _ in range(3):
            reads.append(("student", "/api/levels", tok))
    for _ in range(6):
        reads.append(("teacher", "/api/teacher/students", tokens["t_concurrency"]))
        reads.append(("leader", "/api/dashboard/class-progress", tokens["l_concurrency"]))

    def run_read(item: tuple[str, str, str]) -> tuple[str, int]:
        role, path, token = item
        with httpx.Client(timeout=30) as client:
            body = api(client, "GET", path, token)
        return role, body["code"]

    with ThreadPoolExecutor(max_workers=24) as pool:
        read_results = list(pool.map(run_read, reads))
    bad = [r for r in read_results if r[1] != 0]
    expect("并发读取全部成功", len(bad), 0)

    print("\n=== 3. 同一学生双击提交同一关 ===")
    def double_submit(index: int) -> list[int]:
        tok = tokens[f"stu_concurrency_{index}"]
        def once(_: int) -> int:
            with httpx.Client(timeout=30) as client:
                body = api(client, "POST", "/api/levels/submit", tok,
                           json={"levelId": "lv-concurrency-1", "type": "choice",
                                 "answer": "A"})
            return body["code"]
        with ThreadPoolExecutor(max_workers=2) as inner:
            return list(inner.map(once, range(2)))

    with ThreadPoolExecutor(max_workers=STUDENT_COUNT) as pool:
        submit_codes = list(pool.map(double_submit, range(1, STUDENT_COUNT + 1)))
    expect("双击提交全部成功", sum(1 for codes in submit_codes for c in codes if c == 0),
           STUDENT_COUNT * 2)
    with session_scope() as db:
        rows = db.execute(select(LevelProgress).where(
            LevelProgress.levelId == "lv-concurrency-1",
            LevelProgress.termId == TERM,
        )).scalars().all()
        attempts = {row.userId: row.attempts for row in rows}
        expect("每名学生只有一条进度", len(rows), STUDENT_COUNT)
        expect("尝试次数无丢失", sorted(attempts.values()), [2] * STUDENT_COUNT)

    print("\n=== 4. 答对与答错并发提交 ===")
    def mixed_submit(index: int) -> list[int]:
        tok = tokens[f"stu_concurrency_{index}"]
        answers = ["A", "B"]
        def once(answer: str) -> int:
            with httpx.Client(timeout=30) as client:
                body = api(client, "POST", "/api/levels/submit", tok,
                           json={"levelId": "lv-concurrency-2", "type": "choice",
                                 "answer": answer})
            return body["code"]
        with ThreadPoolExecutor(max_workers=2) as inner:
            return list(inner.map(once, answers))

    with ThreadPoolExecutor(max_workers=STUDENT_COUNT) as pool:
        mixed_codes = list(pool.map(mixed_submit, range(1, STUDENT_COUNT + 1)))
    expect("对错并发提交全部成功", sum(1 for codes in mixed_codes for c in codes if c == 0),
           STUDENT_COUNT * 2)
    with session_scope() as db:
        rows = db.execute(select(LevelProgress).where(
            LevelProgress.levelId == "lv-concurrency-2",
            LevelProgress.termId == TERM,
        )).scalars().all()
        completed = [row for row in rows if row.status == "completed"]
        expect("答对状态未被晚到的错误提交回退", len(completed), STUDENT_COUNT)
        expect("答对得分为满分", {row.score for row in completed}, {10})

    print("\n=== 5. 同学期并发批量导入同一学号 ===")
    payload = {"students": [
        {"username": "bulk_concurrency", "realName": "并发导入生", "className": CLASS_NAME},
    ]}
    def bulk_import(_: int) -> int:
        with httpx.Client(timeout=60) as client:
            body = api(client, "POST", "/api/teacher/students/batch",
                       tokens["t_concurrency"], json=payload)
        return body["code"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        bulk_codes = list(pool.map(bulk_import, range(2)))
    expect("两次并发导入均返回成功", bulk_codes, [0, 0])
    with session_scope() as db:
        count = db.scalar(select(func.count()).select_from(User).where(
            User.username == "bulk_concurrency")) or 0
        expect("同一学号只创建一次", count, 1)
finally:
    server.should_exit = True
    thread.join(timeout=15)
    shutil.rmtree(TMP_DIR, ignore_errors=True)

print()
if failures:
    print(f"FAILED | {len(failures)} 项未通过")
    for item in failures:
        print(f"  - {item}")
    raise SystemExit(1)
print("ALL PASS | 并发与多账号链路自检通过")
