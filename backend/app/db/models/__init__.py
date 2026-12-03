"""ORM 模型统一导出。

``create_all`` 需要所有模型在此导入，确保元数据注册完整。
"""
from __future__ import annotations

from app.db.models.user import User
from app.db.models.term import Term, TermEnrollment
from app.db.models.level import Level, LevelAttempt, LevelProgress
from app.db.models.section import Section
from app.db.models.course import CourseMaterial, TeamMember, ClassInfo
from app.db.models.course_file import CourseFile
from app.db.models.qa import QaRecord, PlazaQuestion, PlazaAnswer
from app.db.models.gamification import Badge, UserBadge
from app.db.models.plagiarism import (
    PlagiarismTask,
    PlagiarismRecord,
    PlagiarismConfig,
    PlagiarismTemplate,
)
from app.db.models.assignment import AssignmentFile, AssignmentFolder
from app.db.models.material import MaterialFolder, MaterialFile
from app.db.models.grading import CodeSubmission
from app.db.models.patrol import PatrolAction, PatrolFinding, PatrolNotice, PatrolRun

__all__ = [
    "User",
    "Term",
    "TermEnrollment",
    "Level",
    "LevelAttempt",
    "LevelProgress",
    "Section",
    "CourseMaterial",
    "TeamMember",
    "ClassInfo",
    "CourseFile",
    "QaRecord",
    "PlazaQuestion",
    "PlazaAnswer",
    "Badge",
    "UserBadge",
    "PlagiarismTask",
    "PlagiarismRecord",
    "PlagiarismConfig",
    "PlagiarismTemplate",
    "AssignmentFile",
    "AssignmentFolder",
    "MaterialFolder",
    "MaterialFile",
    "CodeSubmission",
    "PatrolRun",
    "PatrolFinding",
    "PatrolAction",
    "PatrolNotice",
]
