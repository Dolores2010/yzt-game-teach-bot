"""Pydantic 请求/响应模型与统一响应封装。

统一响应格式：``{"code": 0, "data": {...}, "msg": "success"}``
"""
from typing import Any, List, Optional

from pydantic import BaseModel, Field


# ----------------------- 统一响应 -----------------------
class APIResponse(BaseModel):
    """所有接口统一返回结构。"""

    code: int = 0
    data: Any = None
    msg: str = "success"

    @classmethod
    def ok(cls, data: Any = None, msg: str = "success") -> "APIResponse":
        return cls(code=0, data=data, msg=msg)

    @classmethod
    def fail(cls, msg: str, code: int = 1, data: Any = None) -> "APIResponse":
        return cls(code=code, data=data, msg=msg)


# ----------------------- 智能问答（RAG）-----------------------
class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, description="学生提问")
    user_id: str = Field(default="anonymous", description="用户 ID")


class Source(BaseModel):
    doc: str = Field(..., description="文档名称")
    page: Optional[int] = Field(default=None, description="页码 / 幻灯片页（无则为 null）")


class AnswerData(BaseModel):
    answer: str
    sources: List[Source] = Field(default_factory=list)


# ----------------------- 求助广场 -----------------------
class PlazaQuestionCreate(BaseModel):
    user_id: str = Field(default="anonymous", description="提问者 ID")
    title: str = Field(..., min_length=1, max_length=200, description="问题标题")
    content: str = Field(default="", description="问题详情")


class PlazaAnswerCreate(BaseModel):
    user_id: str = Field(default="anonymous", description="回答者 ID")
    content: str = Field(..., min_length=1, description="回答内容")


# ----------------------- 查重系统 -----------------------
class PlagiarismTaskCreate(BaseModel):
    assignment_id: str = Field(..., description="作业/关卡 ID")
    threshold: float = Field(default=0.7, ge=0.0, le=1.0, description="综合重复率阈值（仅展示/风险分级）")
    code_threshold: float = Field(default=0.75, ge=0.0, le=1.0, description="代码维度判定阈值")
    report_threshold: float = Field(default=0.75, ge=0.0, le=1.0, description="报告维度判定阈值")
    code_weight: float = Field(default=0.4, ge=0.0, le=1.0, description="综合分-代码权重")
    report_weight: float = Field(default=0.6, ge=0.0, le=1.0, description="综合分-报告权重")


class PlagiarismTask(BaseModel):
    task_id: str = Field(..., description="任务 ID")
    assignment_id: str = Field(..., description="作业/关卡 ID")
    status: str = Field(..., description="状态：processing / completed / failed")
    total_pairs: int = Field(default=0, description="总相似度对数量")
    high_risk_count: int = Field(default=0, description="高风险数量")
    medium_risk_count: int = Field(default=0, description="中风险数量")
    low_risk_count: int = Field(default=0, description="低风险数量")
    threshold: float = Field(default=0.7, description="综合重复率阈值（仅展示/风险分级）")
    code_threshold: float = Field(default=0.75, description="代码维度判定阈值")
    report_threshold: float = Field(default=0.75, description="报告维度判定阈值")
    code_weight: float = Field(default=0.4, description="综合分-代码权重")
    report_weight: float = Field(default=0.6, description="综合分-报告权重")
    file_path: str = Field(default="", description="上传文件路径")
    error_msg: str = Field(default="", description="错误信息")
    created_at: str = Field(..., description="创建时间")
    completed_at: str = Field(default="", description="完成时间")


class PlagiarismRecord(BaseModel):
    id: int = Field(..., description="记录 ID")
    task_id: str = Field(..., description="任务 ID")
    student1_id: str = Field(..., description="学生1 ID")
    student1_name: str = Field(default="", description="学生1姓名")
    student2_id: str = Field(..., description="学生2 ID")
    student2_name: str = Field(default="", description="学生2姓名")
    code_similarity: float = Field(default=0, ge=0.0, le=1.0, description="代码相似度")
    report_similarity: float = Field(default=0, ge=0.0, le=1.0, description="报告相似度")
    combined_similarity: float = Field(default=0, ge=0.0, le=1.0, description="综合相似度")
    risk_level: str = Field(default="low", description="风险等级：high / medium / low")
    flagged: bool = Field(default=False, description="是否标记")
    reviewed: bool = Field(default=False, description="是否已审核")
    review_result: str = Field(default="", description="审核结果：confirmed / rejected")
    review_note: str = Field(default="", description="审核备注")
    created_at: str = Field(..., description="创建时间")


class PlagiarismReport(BaseModel):
    task_id: str = Field(..., description="任务 ID")
    assignment_id: str = Field(..., description="作业/关卡 ID")
    status: str = Field(..., description="状态")
    total_pairs: int = Field(default=0, description="总相似度对数量")
    high_risk_count: int = Field(default=0, description="高风险数量")
    medium_risk_count: int = Field(default=0, description="中风险数量")
    low_risk_count: int = Field(default=0, description="低风险数量")
    threshold: float = Field(default=0.7, description="综合重复率阈值（仅展示/风险分级）")
    code_threshold: float = Field(default=0.75, description="代码维度判定阈值")
    report_threshold: float = Field(default=0.75, description="报告维度判定阈值")
    code_weight: float = Field(default=0.4, description="综合分-代码权重")
    report_weight: float = Field(default=0.6, description="综合分-报告权重")
    pairs: List[PlagiarismRecord] = Field(default_factory=list, description="相似度对列表")
    created_at: str = Field(..., description="创建时间")


class PlagiarismFlagRequest(BaseModel):
    flagged: bool = Field(..., description="是否标记")


class PlagiarismReviewRequest(BaseModel):
    result: str = Field(..., description="审核结果：confirmed / rejected")
    note: str = Field(default="", description="审核备注")


class PlagiarismConfigUpdate(BaseModel):
    key: str = Field(..., description="配置键")
    value: str = Field(..., description="配置值")
    description: str = Field(default="", description="配置描述")
