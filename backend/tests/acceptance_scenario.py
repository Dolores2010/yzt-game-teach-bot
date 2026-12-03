"""End-to-end local API scenario against a disposable database."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
import tempfile
from unittest.mock import patch
from io import BytesIO
from zipfile import ZipFile


def main() -> None:
    # Windows 上 ChromaDB 会一直持有索引文件句柄，退出时删除临时目录会抛
    # PermissionError（用例本身已通过，却在清理阶段失败）。改用忽略清理错误。
    with tempfile.TemporaryDirectory(prefix="yzt-api-acceptance-",
                                     ignore_cleanup_errors=True) as data_dir:
        os.environ["YZT_DATA_DIR"] = data_dir
        os.environ["CHAT_BACKEND"] = "local"
        os.environ["EMBEDDING_BACKEND"] = "local"
        os.environ["DOLOS_USE_DOCKER"] = "false"

        from fastapi.testclient import TestClient
        from sqlalchemy import func, select
        from docx import Document

        from app.db.models.course import ClassInfo
        from app.db.models.gamification import Badge, UserBadge
        from app.db.models.level import Level
        from app.db.models.term import Term, TermEnrollment
        from app.db.models.user import User
        from app.db.session import SessionLocal
        from app.main import app
        from scripts import bootstrap as bootstrap_module

        def expect(response, code: int = 0):
            body = response.json()
            assert body["code"] == code, f"{response.request.method} {response.request.url}: {body}"
            return body["data"]

        with TestClient(app) as client:
            with SessionLocal() as db:
                assert db.scalar(select(func.count()).select_from(User)) == 0
                assert db.scalar(select(func.count()).select_from(Term)) == 0
                assert db.scalar(select(func.count()).select_from(ClassInfo)) == 0
                assert db.scalar(select(func.count()).select_from(Level)) == 0
                assert db.scalar(select(func.count()).select_from(UserBadge)) == 0
                assert db.scalar(select(func.count()).select_from(Badge)) == 12

            with patch("builtins.input", side_effect=["admin", "课程组长", "2026-2027"]), \
                 patch("scripts.bootstrap.getpass.getpass",
                       side_effect=["StrongPass123", "StrongPass123"]):
                assert bootstrap_module.main() == 0
            try:
                bootstrap_module.bootstrap("second", "另一组长", "StrongPass123", "2026-2027")
                raise AssertionError("Duplicate bootstrap succeeded")
            except ValueError:
                pass
            expect(client.get("/api/user/info"), 4010)
            expect(client.post("/api/user/login", json={"username": "admin", "password": "wrong"}), 4001)
            leader_token = expect(client.post("/api/user/login", json={
                "username": "admin", "password": "StrongPass123",
            }))["token"]
            leader = {"Authorization": f"Bearer {leader_token}"}
            expect(client.get("/api/user/info", headers=leader))
            expect(client.post("/api/user/logout", headers=leader))
            assert client.post("/api/user/switch-role", headers=leader).status_code == 404

            created_teacher = expect(client.post("/api/course/team", headers=leader, json={
                "username": "teacher-a", "realName": "教师甲", "classIds": [], "classNames": [],
            }))
            assert expect(client.get("/api/course/team", headers=leader))["total"] == 2
            expect(client.put(f"/api/course/team/{created_teacher['userId']}", headers=leader,
                              json={"email": "teacher@example.test"}))
            teacher_token = expect(client.post("/api/user/login", json={
                "username": "teacher-a", "password": "123456",
            }))["token"]
            teacher = {"Authorization": f"Bearer {teacher_token}"}
            expect(client.post("/api/course/level-configs", headers=teacher, json={"title": "越权"}), 4001)
            expect(client.get("/api/course/level-configs", headers=teacher), 4001)
            expect(client.get("/api/course/team", headers=teacher), 4001)
            expect(client.post("/api/terms", headers=teacher,
                               json={"academicYear": "2029-2030"}), 4001)
            students = expect(client.post("/api/teacher/students/batch", headers=teacher, json={
                "students": [
                    {"username": "s001", "realName": "学生甲", "className": "一班"},
                    {"username": "s002", "realName": "学生乙", "className": "二班"},
                ],
            }))["list"]
            assert len(students) == 2
            assert len(expect(client.get("/api/course/classes", headers=teacher))) == 2
            assert len(expect(client.get("/api/teacher/students", headers=teacher))["list"]) == 2
            assert expect(client.get("/api/course/info", headers=leader))["studentCount"] == 2
            expect(client.get("/api/dashboard/class-progress", headers=teacher))
            expect(client.get("/api/dashboard/risk-students", headers=teacher))
            expect(client.get("/api/dashboard/submit-stats", headers=teacher))
            expect(client.post("/api/course/team", headers=leader, json={
                "username": "teacher-b", "realName": "教师乙", "classIds": [], "classNames": [],
            }))
            other_token = expect(client.post("/api/user/login", json={
                "username": "teacher-b", "password": "123456",
            }))["token"]
            other_teacher = {"Authorization": f"Bearer {other_token}"}
            assert expect(client.get("/api/teacher/students", headers=other_teacher))["list"] == []
            expect(client.get("/api/teacher/students", headers=other_teacher,
                              params={"classId": students[0]["classId"]}), 4001)
            expect(client.post("/api/teacher/students/batch", headers=teacher, json={
                "students": [{"username": "s003", "realName": "学生丙"}],
            }), 4000)
            expect(client.post("/api/teacher/students/batch", headers=teacher,
                               json={"students": []}), 4000)
            expect(client.post("/api/teacher/students/batch", headers=teacher, json={
                "students": [{"username": "s003", "realName": "学生丙", "className": "一班"},
                             {"username": "", "realName": "无效学生", "className": "一班"}],
            }), 4000)
            assert len(expect(client.get("/api/teacher/students", headers=teacher))["list"]) == 2

            student_id = students[0]["id"]
            student_token = expect(client.post("/api/user/login", json={
                "username": "s001", "password": "123456",
            }))["token"]
            student = {"Authorization": f"Bearer {student_token}"}
            expect(client.get("/api/dashboard/overview", headers=student), 4001)
            expect(client.post(f"/api/gamification/students/{student_id}/badges/b-1",
                               headers=student), 4001)
            expect(client.get("/api/course/level-configs", headers=student), 4001)
            expect(client.get("/api/course/team", headers=student), 4001)
            expect(client.post(f"/api/gamification/students/{student_id}/badges/b-1",
                               headers=other_teacher), 4001)
            expect(client.post(f"/api/gamification/students/{student_id}/badges/b-1",
                               headers=teacher))
            expect(client.post(f"/api/gamification/students/{student_id}/badges/missing",
                               headers=teacher), 4004)
            awards = expect(client.get(f"/api/gamification/students/{student_id}/badges",
                                       headers=teacher))
            assert next(b for b in awards if b["id"] == "b-1")["unlocked"]
            expect(client.delete(f"/api/gamification/students/{student_id}/badges/b-1",
                                 headers=teacher))

            level = expect(client.post("/api/course/level-configs", headers=leader, json={
                "title": "第一关", "type": "basic", "order": 1, "status": "active",
                "question": {"type": "choice", "title": "选择", "correctAnswer": "A",
                             "options": [{"label": "正确", "value": "A"}]},
            }))
            expect(client.get("/api/course/level-configs", headers=leader,
                              params={"page": 0}), 4000)
            expect(client.put(f"/api/course/level-configs/{level['id']}", headers=leader,
                              json={"label": "已更新"}))
            assert expect(client.get("/api/course/level-configs", headers=leader))["total"] == 1
            imported = expect(client.post("/api/course/level-configs/batch", headers=leader,
                json={"levels": [{"title": "临时关卡", "type": "basic", "order": 99,
                                   "enabled": False}]}))["list"][0]
            expect(client.delete(f"/api/course/level-configs/{imported['id']}", headers=leader))
            assert len(expect(client.get("/api/levels", headers=student))) == 1
            expect(client.post("/api/levels/submit", headers=student,
                               json={"type": "choice", "answer": "A"}), 4000)
            assert expect(client.post("/api/levels/submit", headers=student, json={
                "levelId": level["id"], "type": "choice", "answer": "A",
            }))["correct"]
            assert expect(client.get(f"/api/levels/{level['id']}/progress", headers=student))["status"] == "completed"
            assert expect(client.get("/api/gamification/rankings", headers=student))["items"]
            expect(client.get("/api/dashboard/overview", headers=teacher))
            code_level = expect(client.post("/api/course/level-configs", headers=leader, json={
                "title": "代码题", "type": "basic", "order": 2,
                "question": {"type": "code", "title": "编写函数"},
            }))
            expect(client.post("/api/levels/submit", headers=student, json={
                "levelId": code_level["id"], "type": "code",
                "code": "def solve():\n    return 42\n",
            }))
            submissions = expect(client.get("/api/grading/submissions", headers=teacher))
            assert submissions and submissions[0]["studentId"] == student_id
            assert expect(client.get("/api/grading/submissions", headers=other_teacher)) == []
            submission_id = submissions[0]["id"]
            expect(client.get(f"/api/grading/submissions/{submission_id}", headers=teacher))
            expect(client.post(f"/api/grading/submissions/{submission_id}/grade",
                               headers=teacher, json={"score": 999}), 4000)
            expect(client.post(f"/api/grading/submissions/{submission_id}/grade",
                               headers=teacher, json={"score": 8, "comment": "已批阅"}))
            challenge = expect(client.post("/api/course/level-configs", headers=leader, json={
                "title": "挑战题", "type": "challenge", "order": 1,
                "question": {"type": "code", "title": "完成挑战"},
            }))
            assert expect(client.get("/api/challenges", headers=student))[0]["unlocked"]
            assert expect(client.get("/api/challenges", headers=student))[0]["status"] == "active"
            assert expect(client.post("/api/challenges/submit", headers=student, json={
                "levelId": challenge["id"], "type": "code",
                "code": "def solve():\n    return 'an answer that is long enough for the challenge validation'\n",
            }))["correct"]

            # Student help, local RAG, and cross-user answer acceptance.
            qa = expect(client.post("/api/qa/ask", headers=student, json={
                "question": "什么是智能体？", "user_id": "admin",
            }))
            expect(client.get("/api/qa/history", headers=student,
                              params={"page": 0}), 4000)
            assert "answer" in qa
            history = expect(client.get("/api/qa/history", headers=student))
            assert history["list"] and history["list"][0]["userId"] == student_id
            forwarded = expect(client.get("/api/qa/forwarded", headers=teacher))
            assert forwarded["list"] and forwarded["list"][0]["status"] == "forwarded"
            expect(client.get("/api/qa/forwarded", headers=student), 4001)
            expect(client.put(f"/api/qa/questions/{forwarded['list'][0]['id']}/resolve",
                              headers=teacher, json={"answer": "教师验收解答"}))
            stream = client.post("/api/qa/ask/stream", headers=student, json={
                "question": "什么是智能体？", "user_id": "admin",
            })
            assert stream.status_code == 200 and "data:" in stream.text
            question = expect(client.post("/api/plaza/questions", headers=student, json={
                "title": "请解释智能体", "content": "需要帮助", "user_id": "admin",
            }))
            assert question["userId"] == student_id
            second_token = expect(client.post("/api/user/login", json={
                "username": "s002", "password": "123456",
            }))["token"]
            second = {"Authorization": f"Bearer {second_token}"}
            assert not expect(client.get("/api/challenges", headers=second))[0]["unlocked"]
            expect(client.get(f"/api/challenges/{challenge['id']}", headers=second), 4003)
            expect(client.post("/api/challenges/submit", headers=second, json={
                "levelId": challenge["id"], "type": "code", "code": "x" * 60,
            }), 4003)
            answer = expect(client.post(f"/api/plaza/questions/{question['id']}/answers",
                                        headers=second, json={"content": "这是解答", "user_id": "admin"}))
            expect(client.post(f"/api/plaza/answers/{answer['id']}/accept", headers=second), 4001)
            expect(client.post(f"/api/plaza/answers/{answer['id']}/accept", headers=student))
            assert expect(client.get(f"/api/plaza/questions/{question['id']}",
                                     headers=student))["status"] == "resolved"
            assert expect(client.get("/api/plaza/questions", headers=student))["total"] == 1

            # Real document upload and local vector indexing (no gateway).
            folder = expect(client.post("/api/course/materials/folders", headers=leader,
                                        json={"folder_name": "讲义"}))
            expect(client.post("/api/course/materials/folders", headers=teacher,
                               json={"folder_name": "越权"}), 4001)
            doc = Document()
            doc.add_paragraph("智能体能够感知环境并根据目标采取行动。")
            document_bytes = BytesIO()
            doc.save(document_bytes)
            direct = expect(client.post("/api/knowledge/ingest", headers=leader,
                files={"file": ("direct.docx", document_bytes.getvalue(),
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}))
            assert direct["chunks"] > 0
            assert any(item["doc"] == "direct.docx" for item in expect(
                client.get("/api/knowledge/documents", headers=leader))["items"])
            expect(client.delete("/api/knowledge/documents/direct.docx", headers=leader))
            expect(client.post("/api/knowledge/ingest", headers=leader,
                files={"file": ("scope.docx", document_bytes.getvalue(),
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}))
            material = expect(client.post("/api/course/materials/files", headers=leader,
                files={"file": ("lesson.docx", document_bytes.getvalue(),
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
                data={"folder_id": folder["folder_id"]}))
            material_id = material["file_id"]
            expect(client.put(f"/api/course/materials/folders/{folder['folder_id']}",
                              headers=leader, json={"folder_name": "课程讲义"}))
            assert expect(client.get("/api/course/materials/files", headers=leader,
                                     params={"folder_id": folder["folder_id"]}))["items"]
            assert client.get(f"/api/course/materials/files/{material_id}/download",
                              headers=student).content == document_bytes.getvalue()
            expect(client.post(f"/api/course/materials/files/{material_id}/reindex", headers=leader))
            expect(client.put(f"/api/course/materials/files/{material_id}", headers=leader,
                              json={"file_name": "renamed.docx"}))
            expect(client.put(f"/api/course/materials/files/{material_id}/replace", headers=leader,
                files={"file": ("updated.docx", document_bytes.getvalue(),
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}))
            expect(client.get("/api/knowledge/documents", headers=leader))
            assert client.get(f"/api/course/materials/folders/{folder['folder_id']}/download",
                              headers=leader).status_code == 200
            metadata = expect(client.post("/api/course/materials", headers=leader,
                json={"title": "元数据资料", "fileName": "metadata.txt"}))
            assert expect(client.get("/api/course/materials", headers=leader))["total"] == 1
            batch_metadata = expect(client.post("/api/course/materials/batch", headers=leader,
                json={"files": [{"title": "批量资料", "fileName": "bulk.txt"}]}))["list"][0]
            expect(client.delete(f"/api/course/materials/{metadata['id']}", headers=leader))
            expect(client.delete(f"/api/course/materials/{batch_metadata['id']}", headers=leader))

            # Course drive and plagiarism management in offline mode.
            drive_folder = expect(client.post("/api/course/files/folder", headers=leader,
                                              json={"name": "资料"}))
            expect(client.post("/api/course/files/folder", headers=leader,
                               json={"name": ""}), 4001)
            drive_file = expect(client.post("/api/course/files/upload", headers=leader,
                files={"file": ("notes.txt", b"local notes", "text/plain")},
                data={"parentId": drive_folder["id"]}))
            assert expect(client.get("/api/course/files", headers=leader,
                                     params={"parentId": drive_folder["id"]}))["list"]
            assert client.get(f"/api/course/files/{drive_file['id']}/download",
                              headers=leader).content == b"local notes"
            expect(client.put(f"/api/course/files/{drive_file['id']}/move", headers=leader,
                              json={"parentId": None}))
            # 入库是组长独有能力：教师被拒，组长成功
            expect(client.post(f"/api/course/files/{drive_file['id']}/ingest",
                               headers=teacher), 4001)
            ingested = expect(client.post(f"/api/course/files/{drive_file['id']}/ingest",
                                          headers=leader))
            assert ingested["chunks"] >= 1, ingested
            expect(client.delete(f"/api/course/files/{drive_file['id']}", headers=leader))
            expect(client.delete(f"/api/course/files/{drive_folder['id']}", headers=leader))

            plagiarism_folder = expect(client.post("/api/plagiarism/folders", headers=teacher,
                                                    json={"folder_name": "作业"}))
            expect(client.post("/api/plagiarism/files", headers=teacher,
                files={"file": ("bad.txt", b"bad", "text/plain")}), 4001)
            expect(client.put(f"/api/plagiarism/folders/{plagiarism_folder['folder_id']}",
                              headers=teacher, json={"folder_name": "作业归档"}))
            expect(client.get("/api/plagiarism/config", headers=teacher))
            expect(client.put("/api/plagiarism/config/code_threshold", headers=teacher,
                              json={"value": 0.8, "description": "验收配置"}))
            assert expect(client.get("/api/plagiarism/config/code_threshold",
                                     headers=teacher))["value"] == 0.8
            expect(client.get("/api/plagiarism/tasks", headers=teacher))
            expect(client.get("/api/plagiarism/records", headers=teacher))
            expect(client.get("/api/plagiarism/templates", headers=teacher))
            template = expect(client.post("/api/plagiarism/templates", headers=teacher,
                files={"file": ("report.docx", document_bytes.getvalue(),
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}))
            assert expect(client.get("/api/plagiarism/templates", headers=teacher))["items"]
            expect(client.delete(f"/api/plagiarism/templates/{template['template_id']}",
                                 headers=teacher))
            expect(client.get("/api/plagiarism/files-by-folder", headers=teacher,
                              params={"folder_id": plagiarism_folder["folder_id"]}))
            assignment_ids = []
            for index in (1, 2):
                archive = BytesIO()
                with ZipFile(archive, "w") as zip_file:
                    zip_file.writestr("solution.py", "def solve():\n    return 42\n" * 8)
                uploaded = expect(client.post("/api/plagiarism/files", headers=teacher,
                    files={"file": (f"student{index}.zip", archive.getvalue(), "application/zip")},
                    data={"folder_id": plagiarism_folder["folder_id"]}))
                assignment_ids.append(uploaded["file_id"])
            task = expect(client.post("/api/plagiarism/tasks/from-files", headers=teacher,
                                      json={"file_ids": assignment_ids,
                                            "assignment_name": "本地查重验收"}))
            task_id = task["task_id"]
            task_detail = expect(client.get(f"/api/plagiarism/tasks/{task_id}", headers=teacher))
            assert task_detail["status"] == "completed", task_detail
            report = expect(client.get(f"/api/plagiarism/tasks/{task_id}/report", headers=teacher))
            assert report["pairs"], report
            records = expect(client.get("/api/plagiarism/records", headers=teacher,
                                        params={"task_id": task_id}))
            assert records["items"], records
            record_id = records["items"][0]["id"]
            expect(client.put(f"/api/plagiarism/records/{record_id}/flag", headers=teacher,
                              json={"flagged": 1}))
            expect(client.put(f"/api/plagiarism/records/{record_id}/review", headers=teacher,
                              json={"status": "confirmed", "review_note": "已核对"}))
            expect(client.get(f"/api/plagiarism/records/{record_id}", headers=teacher))
            disposable_task = expect(client.post("/api/plagiarism/tasks/from-files",
                headers=teacher, json={"file_ids": assignment_ids,
                                       "assignment_name": "删除验收"}))
            expect(client.delete(f"/api/plagiarism/tasks/{disposable_task['task_id']}",
                                 headers=teacher))
            for file_id in assignment_ids:
                expect(client.delete(f"/api/plagiarism/files/{file_id}", headers=teacher))
            disposable_folder = expect(client.post("/api/plagiarism/folders", headers=teacher,
                                                  json={"folder_name": "待删除"}))
            expect(client.delete(f"/api/plagiarism/folders/{disposable_folder['folder_id']}",
                                 headers=teacher))

            term = expect(client.post("/api/terms", headers=leader, json={
                "academicYear": "2027-2028", "semester": 2,
            }))
            assert term["status"] == "archived"
            expect(client.get(f"/api/terms/{term['termId']}/summary", headers=leader))
            expect(client.post("/api/terms/current", headers=student,
                               json={"termId": term["termId"]}), 4001)
            expect(client.post("/api/terms/current", headers=leader,
                               json={"termId": term["termId"]}))
            expect(client.get("/api/levels", headers=student), 4001)
            assert [item["termId"] for item in expect(
                client.get("/api/terms", headers=student))] == ["2026-2027-2"]
            expect(client.get(f"/api/plagiarism/tasks/{task_id}", headers=teacher), 4004)
            expect(client.get(f"/api/plagiarism/tasks/{task_id}/report", headers=teacher), 4004)
            expect(client.get(f"/api/plagiarism/records/{record_id}", headers=teacher), 4004)
            expect(client.get("/api/plagiarism/records", headers=teacher,
                              params={"task_id": task_id}), 4004)
            expect(client.put(f"/api/plagiarism/records/{record_id}/flag", headers=teacher,
                              json={"flagged": 0}), 4004)
            expect(client.put(f"/api/plagiarism/folders/{plagiarism_folder['folder_id']}",
                              headers=teacher, json={"folder_name": "跨学期修改"}), 4004)
            old_leader = {**leader, "X-Term-Id": "2026-2027-2"}
            expect(client.get(f"/api/course/materials/files/{material_id}/download",
                              headers=leader), 4004)
            expect(client.post("/api/course/materials/inherit", headers=leader, json={
                "fromTermId": "2026-2027-2", "folderIds": [folder["folder_id"]],
            }))
            assert not any(item["doc"] == "scope.docx" for item in expect(
                client.get("/api/knowledge/documents", headers=leader))["items"])
            assert any(item["doc"] == "scope.docx" for item in expect(
                client.get("/api/knowledge/documents", headers=old_leader))["items"])
            expect(client.post("/api/knowledge/ingest", headers=old_leader,
                files={"file": ("blocked.docx", document_bytes.getvalue(),
                                "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}), 4003)
            expect(client.get("/api/course/materials/folders", headers=old_leader))
            old_term = {**teacher, "X-Term-Id": "2026-2027-2"}
            expect(client.post("/api/teacher/students/batch", headers=old_term, json={
                "students": [{"username": "old", "realName": "旧数据", "className": "一班"}],
            }), 4003)
            assert expect(client.get("/api/teacher/students", headers=teacher))["list"] == []
            expect(client.post("/api/course/team", headers=leader, json={
                "username": "teacher-a", "realName": "教师甲", "classIds": [], "classNames": [],
            }))
            expect(client.post("/api/teacher/students/batch", headers=teacher, json={
                "students": [{"username": "s001", "realName": "学生甲", "className": "新班"}],
            }))
            current = expect(client.get("/api/teacher/students", headers=teacher))["list"]
            assert len(current) == 1 and current[0]["className"] == "新班"
            expect(client.delete(f"/api/teacher/students/{student_id}", headers=other_teacher), 4001)
            expect(client.delete(f"/api/teacher/students/{student_id}", headers=teacher))
            assert expect(client.get("/api/teacher/students", headers=teacher))["list"] == []
            previous = expect(client.get("/api/teacher/students", headers=old_term))["list"]
            assert len(previous) == 2 and previous[0]["className"] in ("一班", "二班")
            with SessionLocal() as db:
                assert db.scalar(select(func.count()).select_from(TermEnrollment)) == 2
            print("PASS: empty startup, bootstrap, auth, classes, badges, levels, dashboard, files, QA, plagiarism management, terms")

        with TestClient(app) as client:
            with SessionLocal() as db:
                assert db.scalar(select(func.count()).select_from(User)) == 5
                assert db.scalar(select(func.count()).select_from(Term)) == 2
                assert db.scalar(select(func.count()).select_from(Badge)) == 12
            print("PASS: restart persistence without demo reseeding")

            payload = {"students": [{
                "username": "s004", "realName": "并发导入学生", "className": "新班",
            }]}
            with ThreadPoolExecutor(max_workers=2) as executor:
                responses = list(executor.map(
                    lambda _: client.post("/api/teacher/students/batch",
                                          headers=teacher, json=payload), range(2),
                ))
            results = [expect(response) for response in responses]
            assert sorted((result["total"], result["enrolled"]) for result in results) == [
                (0, 1), (1, 0),
            ]
            with SessionLocal() as db:
                assert db.scalar(select(func.count()).select_from(User).where(
                    User.username == "s004")) == 1
            print("PASS: simultaneous student imports are idempotent")


if __name__ == "__main__":
    main()
