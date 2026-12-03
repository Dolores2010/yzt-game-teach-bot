from __future__ import annotations

import unittest

from app.services.rag_service import _build_local_answer


class RagFallbackTests(unittest.TestCase):
    def test_local_answer_uses_relevant_course_excerpt_and_source(self) -> None:
        chunks = [
            {
                "doc": "ReAct课程.pdf",
                "page": 2,
                "text": "ReAct通过交替执行推理和行动，让智能体根据工具返回结果持续调整下一步计划。",
            },
            {
                "doc": "其他资料.pdf",
                "page": 1,
                "text": "课程作业应在每周五之前提交。",
            },
        ]

        answer = _build_local_answer("ReAct如何进行推理和行动？", chunks)

        self.assertIn("交替执行推理和行动", answer)
        self.assertIn("[来源1]", answer)
        self.assertNotIn("无法连接大模型服务", answer)

    def test_local_answer_removes_pdf_control_characters(self) -> None:
        answer = _build_local_answer(
            "ReAct是什么？",
            [{"doc": "课程.pdf", "page": 1, "text": "ReAct\x01是\x01推理与行动结合的智能体模式。"}],
        )

        self.assertNotIn("\x01", answer)
        self.assertIn("ReAct 是 推理与行动结合", answer)


if __name__ == "__main__":
    unittest.main()
