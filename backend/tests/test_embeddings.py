from __future__ import annotations

import asyncio
import math
import unittest
from unittest.mock import patch

from app.core.embeddings import embed_texts


def cosine(left: list[float], right: list[float]) -> float:
    return sum(a * b for a, b in zip(left, right))


class LocalEmbeddingTests(unittest.TestCase):
    def test_local_embeddings_are_normalized_and_deterministic(self) -> None:
        with patch("app.core.embeddings.settings.EMBEDDING_BACKEND", "local"):
            vectors = asyncio.run(embed_texts(["智能体任务规划", "智能体任务规划"]))

        self.assertEqual(vectors[0], vectors[1])
        self.assertAlmostEqual(math.sqrt(sum(value * value for value in vectors[0])), 1.0)

    def test_related_chinese_text_is_closer_than_unrelated_text(self) -> None:
        with patch("app.core.embeddings.settings.EMBEDDING_BACKEND", "local"):
            query, related, unrelated = asyncio.run(
                embed_texts(["智能体如何进行任务规划", "智能体任务规划方法", "数据库备份与网络配置"])
            )

        self.assertGreater(cosine(query, related), cosine(query, unrelated))


if __name__ == "__main__":
    unittest.main()
