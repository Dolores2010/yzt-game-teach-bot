"""进程内并发原语。

项目明确禁止多 worker（SQLite / ChromaDB / 后台任务均为进程内单例），
因此进程内锁即可完成互斥。这里只提供**按键分段**的锁，避免过去那种
「一个全局 Lock 把所有教师/所有学期串行化」的写法。

典型用途：
- 学生名单导入：按 ``term_id`` 分段，不同学期互不阻塞；
- 批阅智能体重跑：按 ``submission_id`` 分段，不同提交可并行。
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator


class LockBusy(RuntimeError):
    """非阻塞获取失败：同一 key 上已有任务在运行。"""

    def __init__(self, key: str) -> None:
        super().__init__(f"key {key!r} is busy")
        self.key = key


class KeyedLock:
    """按 key 分段的互斥锁。

    只有 key 相同的调用会互斥，不同 key 完全并行。锁对象按需创建并常驻，
    适用于学期 ID、提交 ID 这类数量有限且可枚举的 key；不要用无限增长的用户
    输入做 key。
    """

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}

    def _lock_for(self, key: str) -> threading.Lock:
        with self._guard:
            lock = self._locks.get(key)
            if lock is None:
                lock = threading.Lock()
                self._locks[key] = lock
            return lock

    @contextmanager
    def acquire(self, key: str, *, blocking: bool = True) -> Iterator[None]:
        """获取 key 对应的锁。

        :param blocking: False 时若已被占用立即抛 :class:`LockBusy`，
            适用于「正在运行就跳过」的幂等场景。
        """
        lock = self._lock_for(key)
        if not lock.acquire(blocking=blocking):
            raise LockBusy(key)
        try:
            yield
        finally:
            lock.release()
