"""生成一份示例课程讲义（DOCX），用于测试 RAG 答疑。

讲义中刻意写入若干"独特且可核对"的事实（评分规则、阈值、步骤数等），
便于验证答案是否真正基于资料，而非模型臆测。
"""
from __future__ import annotations

from pathlib import Path

from docx import Document

OUT = Path(__file__).resolve().parent.parent / "data" / "sample_course_material.docx"


def build() -> Document:
    doc = Document()
    doc.add_heading("《智能体应用开发》课程讲义 · 第一讲", level=0)

    doc.add_heading("第一章 课程总览与评分规则", level=1)
    doc.add_paragraph(
        "本课程名为《智能体应用开发》，配套教学平台代号为“元·智体”，其核心理念是"
        "“管理智能体开发的智能体”。课程面向高校学生，分为零基础与高阶两个层次。"
        "平台设有三类角色：学生、教师、课程组长，权限依次递增。"
    )
    doc.add_paragraph(
        "课程总评分满分为 100 分，由三部分构成：基础关卡占 50 分，隐藏挑战占 30 分，"
        "课堂互助占 20 分。其中隐藏挑战仅在学生完成全部基础关卡后才会解锁。"
        "学生互助积分每被采纳一次回答增加 1 分，互助积分可折算进课堂互助分数。"
    )
    doc.add_paragraph(
        "作业查重采用代码与报告双维度比对，相似度阈值设定为 75%。当两份提交的相似度"
        "达到或超过 75% 时，系统会自动标记为疑似抄袭并提交教师人工复核。查重全过程"
        "在本地完成，学生代码不会上传至任何云端服务。"
    )

    doc.add_heading("第二章 检索增强生成（RAG）原理", level=1)
    doc.add_paragraph(
        "检索增强生成（Retrieval-Augmented Generation，简称 RAG）是一种将外部知识库"
        "与大语言模型结合的技术。它的核心思想是：在让模型作答之前，先从知识库中检索出"
        "与问题最相关的资料片段，再把这些片段作为上下文交给模型，从而让回答有据可依、"
        "减少模型臆造（幻觉）。"
    )
    doc.add_paragraph(
        "本课程实现的 RAG 流程共分为四个步骤：第一步，文档解析，把 PDF、PPTX、DOCX 等"
        "课程文件解析为纯文本；第二步，文本切片，将长文本切分为若干语义片段，每个片段的"
        "长度控制在 500 至 800 个 token 之间；第三步，向量化入库，调用嵌入模型把每个片段"
        "转成向量并写入向量数据库；第四步，检索问答，把学生问题也转成向量，在向量库中检索"
        "最相似的若干片段，连同问题一起送给大模型生成最终答案。"
    )
    doc.add_paragraph(
        "在检索阶段，系统默认返回相似度最高的前 5 个片段（即 Top-K 取值为 5）。"
        "为保证答案的可追溯性，每条回答都会附带“来源”列表，标注片段所属的文档名称与页码。"
    )

    doc.add_heading("第三章 向量检索与嵌入模型", level=1)
    doc.add_paragraph(
        "向量检索的基础是嵌入（Embedding）：嵌入模型会把一段文本映射为一个高维实数向量，"
        "语义相近的文本，其向量在空间中的距离也更近。本课程使用的相似度度量为余弦距离，"
        "余弦距离越小，代表两段文本越相似。"
    )
    doc.add_paragraph(
        "向量数据库负责存储这些向量并提供高效的近似最近邻检索。常见的向量库包括 Chroma、"
        "FAISS、Milvus 等。本课程教学平台选用 Chroma 作为默认向量库，因为它轻量、易于本地"
        "部署，且无需额外的服务器进程。"
    )

    doc.add_heading("第四章 本地化部署与数据隐私", level=1)
    doc.add_paragraph(
        "出于数据隐私的考虑，本课程平台坚持全本地离线部署：大模型推理与向量检索均在本机"
        "完成，学生的作业、代码与学情数据一律不外发至云端。教学平台通过 Ollama 在本地"
        "加载大模型，对外暴露统一的问答与知识库管理接口。"
    )
    doc.add_paragraph(
        "课堂小助手只会加载教师或课程组长授权上传的课程资料。当知识库中没有任何与问题"
        "相关的资料时，助手会明确告知“无法回答”，而不会强行编造答案，以此保证教学内容的"
        "严谨与可信。"
    )
    return doc


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = build()
    doc.save(str(OUT))
    print(f"已生成示例课程文档：{OUT}")
    print(f"段落数：{len(doc.paragraphs)}")


if __name__ == "__main__":
    main()
