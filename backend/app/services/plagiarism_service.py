"""查重核心服务：解压、代码查重（Dolos）、报告查重（Embedding）、综合评分。

使用 BackgroundTasks 异步执行耗时查重任务。
"""
from __future__ import annotations

import csv
import json
import logging
import math
import re
import subprocess
import threading
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import numpy as np

from app.core.config import settings
from app.db import plagiarism_store as db
from app.services import code_similarity

logger = logging.getLogger("yzt")

# 查重比对段的并发上限：Dolos 子进程 + numpy/difflib 属 CPU 密集型，
# 无限制并发只会互相拖慢。默认允许 2 个任务同时跑（可由
# PLAGIARISM_MAX_CONCURRENCY 调整），既不让教师排长队，也不挤占 Web 请求的 CPU。
_COMPARISON_LOCK = threading.Semaphore(settings.PLAGIARISM_MAX_CONCURRENCY)

# 排队等待上一个任务的上限。超时即判定失败并写明原因——绝不让任务无限期
# 停在 processing，否则界面上表现为「查重任务一直没有结束」且无从排查。
_COMPARISON_WAIT_SECONDS = 3600


class PlagiarismError(RuntimeError):
    """查重过程中的错误。"""


def _cosine_similarity(vec1: List[float], vec2: List[float]) -> float:
    """计算两个向量的余弦相似度（等价于 1 - scipy.cosine）。

    手写实现以避免引入 scipy 重依赖，符合离线部署约束。零向量返回 0。
    """
    if not vec1 or not vec2 or len(vec1) != len(vec2):
        return 0.0
    dot = sum(a * b for a, b in zip(vec1, vec2))
    norm1 = math.sqrt(sum(a * a for a in vec1))
    norm2 = math.sqrt(sum(b * b for b in vec2))
    if norm1 == 0.0 or norm2 == 0.0:
        return 0.0
    return dot / (norm1 * norm2)


def _is_junk_file(name: str) -> bool:
    """判断压缩包内是否为应忽略的临时/隐藏文件。

    典型如 Word 打开文档时生成的锁文件（``~$xxx.docx`` / ``.~xxx.docx``）、
    macOS 的 ``__MACOSX`` / ``._xxx`` / ``.DS_Store`` 等——它们并非有效作业文件，
    若当作报告解析会导致 python-docx 抛「Package not found」而使整个任务失败。
    """
    normalized = name.replace("\\", "/")
    base = normalized.rsplit("/", 1)[-1]
    return (
        base.startswith("~")
        or base.startswith(".~")
        or base.startswith("._")
        or base == ".DS_Store"
        or "__MACOSX" in normalized
    )


def extract_zip(zip_path: Path, extract_dir: Path) -> Dict[str, Dict]:
    """解压学生作业压缩包，提取代码文件和报告文件。

    返回：{"student_id": {"code_files": [...], "report_files": [...]}}
    """
    result: Dict[str, Dict] = {}
    
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            if _is_junk_file(info.filename):
                continue

            rel_path = Path(info.filename)
            student_dir = rel_path.parts[0] if rel_path.parts else "unknown"
            
            if student_dir not in result:
                result[student_dir] = {"code_files": [], "report_files": []}
            
            suffix = rel_path.suffix.lower()
            file_path = extract_dir / info.filename
            zf.extract(info, str(extract_dir))
            
            if suffix in settings.CODE_EXTENSIONS:
                result[student_dir]["code_files"].append(str(file_path))
            elif suffix in (".docx", ".doc"):
                result[student_dir]["report_files"].append(str(file_path))

    return result


def extract_zip_flat(zip_path: Path, extract_dir: Path) -> Tuple[List[str], List[str]]:
    """解压单个作业压缩包，把其中所有代码/报告文件归为**一份作业**（一个学生）。

    与 ``extract_zip`` 不同：不按内部子目录拆分学生，适用于「文件=学生」模型下，
    每个已上传 zip 代表一名学生一份作业的场景。

    返回：``(code_files, report_files)`` 绝对路径列表。
    """
    code_files: List[str] = []
    report_files: List[str] = []

    with zipfile.ZipFile(str(zip_path), "r") as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            if _is_junk_file(info.filename):
                continue

            suffix = Path(info.filename).suffix.lower()
            file_path = extract_dir / info.filename
            zf.extract(info, str(extract_dir))

            if suffix in settings.CODE_EXTENSIONS:
                code_files.append(str(file_path))
            elif suffix in (".docx", ".doc"):
                report_files.append(str(file_path))

    return code_files, report_files


def read_file_text(file_path: str) -> str:
    """读取文件文本内容。"""
    path = Path(file_path)
    suffix = path.suffix.lower()
    
    if suffix == ".docx":
        try:
            import docx
            doc = docx.Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        except Exception:
            # 损坏/加密/非法的 docx（如 Word 锁文件）不应导致整个查重任务失败
            return ""
    
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    except Exception:
        return ""


def calculate_text_similarity(text1: str, text2: str) -> float:
    """两段代码/文本的相似度（字符 n-gram Jaccard），转调
    :func:`app.services.code_similarity.calculate_code_similarity`。

    历史实现是 ``set(text1) & set(text2)`` 的**字符集合** Jaccard，衡量的是两边用
    到的不同字符是否一致；同一门语言的任意两份源码字符表几乎完全相同，于是毫不
    相干的作业也恒报 0.9~1.0。查重「明明不一样却 100% 相似」即源于此，已修正。
    """
    return code_similarity.calculate_code_similarity(text1, text2)


# ------------------------- 报告模板去重 -------------------------
_SENTENCE_DELIM = re.compile(r"[。！？!?;；\n\r\t]+")


def _normalize_sentence(seg: str) -> str:
    """句子归一化：去空白、去数字/占位符、转小写。

    去数字可让「实验日期：2024年3月」「实验日期：2024年5月」等只差数字的模板句
    归一到同一形态，便于识别为样板。归一化只用于匹配，保留内容仍是原句。
    """
    s = re.sub(r"\s+", "", seg).lower()
    s = re.sub(r"[0-9０-９]+", "", s)
    return s


def _split_sentences(text: str) -> List[str]:
    """按中英文句末标点/换行切句，返回归一化后的非空句子列表。"""
    if not text:
        return []
    out: List[str] = []
    for seg in _SENTENCE_DELIM.split(text):
        norm = _normalize_sentence(seg)
        if norm:
            out.append(norm)
    return out


def load_template_sentences(template_path: Optional[str]) -> set:
    """从模板文件提取归一化句子集合（仅保留长度≥8 的句子，避免误伤短语）。"""
    if not template_path:
        return set()
    text = read_file_text(template_path)
    return {s for s in _split_sentences(text) if len(s) >= 8}


def build_boilerplate(report_texts: Dict[str, str], template_sentences: set) -> set:
    """构建样板句集合：模板文件句 ∪ 语料中高文档频率(DF)的句子。

    "半数以上同学都写了同一句" 即视为样板/套话，自动剔除——无需上传完整模板。
    """
    boiler = set(template_sentences)
    docs = [t for t in report_texts.values() if t and t.strip()]
    n_docs = len(docs)
    if n_docs >= 3:
        from collections import Counter
        df: Counter = Counter()
        for text in docs:
            for s in set(_split_sentences(text)):
                if len(s) >= 8:
                    df[s] += 1
        threshold = settings.PLAGIARISM_BOILERPLATE_DF
        boiler |= {s for s, c in df.items() if c / n_docs >= threshold}
    return boiler


def _strip_template(text: str, boilerplate: set) -> str:
    """剔除报告中命中样板集合（精确或模糊匹配）的句子，只保留学生独有内容。

    模糊匹配用 ``difflib`` 比率，能识别"填空/小改"过的模板句（如把某个词换掉）。
    """
    if not boilerplate or not text:
        return text
    from difflib import SequenceMatcher
    fuzzy = settings.PLAGIARISM_TEMPLATE_FUZZY
    boiler_list = list(boilerplate)
    matcher = SequenceMatcher(autojunk=False)
    kept: List[str] = []
    for seg in _SENTENCE_DELIM.split(text):
        if not seg.strip():
            continue
        norm = _normalize_sentence(seg)
        if not norm:
            continue
        if norm in boilerplate:  # 精确命中（快）
            continue
        matcher.set_seq2(norm)
        matched = False
        for b in boiler_list:
            # 长度差异过大直接跳过（快速剪枝）
            if abs(len(b) - len(norm)) > max(len(b), len(norm), 1) * 0.5:
                continue
            matcher.set_seq1(b)
            if matcher.quick_ratio() >= fuzzy and matcher.ratio() >= fuzzy:
                matched = True
                break
        if not matched:
            kept.append(seg.strip())
    return "\n".join(kept)


_REPORT_NGRAM_K = 5
_REPORT_MAX_CHARS = 50000
_MINHASH_PERM = 128
_MINHASH_PRIME = (1 << 31) - 1


def _report_ngrams(text: str) -> set:
    """报告文本的字符 n-gram 集合（去空白、限长），用于词法重叠比对。"""
    t = re.sub(r"\s+", "", text)[:_REPORT_MAX_CHARS]
    k = _REPORT_NGRAM_K
    if len(t) < k:
        return set()
    return {t[i:i + k] for i in range(len(t) - k + 1)}


def _report_similarity_matrix(texts: List[str]):
    """报告两两「字符 n-gram 词法重叠(Jaccard)」相似度矩阵。

    只有**真正共享文字**才高分（抄袭本质），同主题各写各的不会误判——这与语义嵌入
    根本不同（嵌入衡量主题相近，会把独立撰写的同题报告判为高相似）。全本地计算，
    不外发学生数据。小班用精确 Jaccard；大班用 MinHash 估计以支撑 600+ 规模。
    """
    import zlib

    m = len(texts)
    sim = np.zeros((m, m), dtype=float)
    sets = [_report_ngrams(t) for t in texts]

    if m <= 120:
        for a in range(m):
            sa = sets[a]
            if not sa:
                continue
            for b in range(a + 1, m):
                sb = sets[b]
                if not sb:
                    continue
                inter = len(sa & sb)
                if inter:
                    sim[a, b] = sim[b, a] = inter / (len(sa) + len(sb) - inter)
        return sim

    # 大规模：MinHash 估计 Jaccard
    rng = np.random.RandomState(42)
    p = _MINHASH_PRIME
    a_coef = rng.randint(1, p, size=_MINHASH_PERM, dtype=np.int64)
    b_coef = rng.randint(0, p, size=_MINHASH_PERM, dtype=np.int64)
    sig = np.full((m, _MINHASH_PERM), p, dtype=np.int64)
    for di, sh in enumerate(sets):
        if not sh:
            continue
        hs = np.fromiter((zlib.crc32(s.encode("utf-8")) % p for s in sh),
                         dtype=np.int64, count=len(sh))
        sig[di] = ((np.outer(hs, a_coef) + b_coef) % p).min(axis=0)
    for col_i in range(_MINHASH_PERM):
        col = sig[:, col_i]
        sim += (col[:, None] == col[None, :]).astype(float)
    sim /= _MINHASH_PERM
    np.fill_diagonal(sim, 0.0)
    return sim


def run_dolos_code_check(code_files: List[str], temp_dir: Path,
                         texts: Optional[Dict[str, str]] = None) -> Dict[Tuple[str, str], float]:
    """代码查重：优先 Dolos（v2，Docker 镜像或原生 CLI），按扩展名分组比对。

    Dolos 做词法/结构指纹匹配，能识别改名、调序、加注释等表面伪装，天然支持整班规模。
    按扩展名分组后**让 Dolos 自动识别语言**（各组同质），避免硬编码语言标识。
    某组 Dolos 失败则该组降级为 n-gram 词法重叠；Dolos 完全不可用则整体降级。
    ``texts`` 为调用方已读好的 ``{路径: 文本}``（缺省则本函数自行读盘），
    仅降级路径需要。返回以文件路径对为键的相似度（0–1）。
    """
    if not code_files:
        return {}

    # 按扩展名分组（每组语言同质，便于 Dolos 自动识别）
    groups: Dict[str, List[str]] = {}
    for f in code_files:
        groups.setdefault(Path(f).suffix.lower(), []).append(f)

    result: Dict[Tuple[str, str], float] = {}
    for idx, files in enumerate(groups.values()):
        if len(files) < 2:
            continue
        pairs = _run_dolos_group(files, temp_dir, idx)
        if pairs is None:
            # 该组 Dolos 不可用 → n-gram 词法重叠降级
            logger.warning(
                "Dolos 不可用（第 %d 组 / %d 个文件），降级为 n-gram 词法重叠："
                "识别不了改名与换序，结果偏低。检查 docker 镜像 %s 与运行用户的 docker 权限。",
                idx, len(files), settings.DOLOS_DOCKER_IMAGE,
            )
            result.update(calculate_code_similarity_fallback(files, texts))
        else:
            logger.info("Dolos 第 %d 组完成：%d 个文件 → %d 对", idx, len(files), len(pairs))
            result.update(pairs)
    return result


def _run_dolos_group(files: List[str], temp_dir: Path, idx: int) -> Optional[Dict[Tuple[str, str], float]]:
    """对同一语言组的代码文件跑一次 Dolos，返回 {(路径1,路径2): 相似度}；失败返回 None。"""
    import shutil

    out_name = f"dolos_out_{idx}"
    out_dir = temp_dir / out_name
    if out_dir.exists():
        try:
            shutil.rmtree(out_dir)
        except Exception:
            pass

    use_docker = settings.DOLOS_USE_DOCKER
    container_to_host: Dict[str, str] = {}

    try:
        if use_docker:
            # 所有代码文件都在 temp_dir 下，将 temp_dir 挂载到容器 /dolos
            container_paths: List[str] = []
            for f in files:
                rel = Path(f).relative_to(temp_dir).as_posix()
                cpath = f"/dolos/{rel}"
                container_paths.append(cpath)
                container_to_host[cpath] = f
            cmd = [
                "docker", "run", "--rm",
                "-v", f"{temp_dir.as_posix()}:/dolos",
                settings.DOLOS_DOCKER_IMAGE,
                "run", "-f", "csv", "-o", f"/dolos/{out_name}",
            ] + container_paths
        else:
            dolos_bin = shutil.which(settings.DOLOS_PATH)
            if not dolos_bin:
                return None
            cmd = [dolos_bin, "run", "-f", "csv", "-o", str(out_dir)] + files

        subprocess.run(cmd, capture_output=True, timeout=settings.DOLOS_TIMEOUT, check=True)
    except Exception as exc:
        logger.warning("Dolos 执行失败（%s 模式）：%s",
                       "docker" if use_docker else "cli", exc)
        return None

    pairs_csv = out_dir / "pairs.csv"
    if not pairs_csv.exists():
        logger.warning("Dolos 未生成 pairs.csv：%s", pairs_csv)
        return None

    result: Dict[Tuple[str, str], float] = {}
    try:
        with open(pairs_csv, newline="", encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                try:
                    sim = float(row.get("similarity", 0))
                except (TypeError, ValueError):
                    continue
                lp = row.get("leftFilePath", "")
                rp = row.get("rightFilePath", "")
                # docker 模式把容器路径映射回宿主路径，以匹配学生映射表
                h1 = container_to_host.get(lp, lp)
                h2 = container_to_host.get(rp, rp)
                result[(h1, h2)] = sim
    except Exception:
        return None
    finally:
        try:
            shutil.rmtree(out_dir)
        except Exception:
            pass

    return result


def calculate_code_similarity_fallback(
    code_files: List[str], texts: Optional[Dict[str, str]] = None
) -> Dict[Tuple[str, str], float]:
    """降级方案：字符 n-gram 词法重叠（见 :mod:`app.services.code_similarity`）。

    比对前先统计一次「跨作业高频代码行」并剔除，避免教师下发的框架代码把所有
    文件对整体抬高。``texts`` 命中则复用调用方已读内容，避免重复读盘。
    """
    source = texts or {}
    group_texts = {f: source[f] if f in source else read_file_text(f) for f in code_files}
    return code_similarity.pairwise_fallback(group_texts)


def get_risk_level(similarity: float) -> str:
    """根据综合相似度确定风险等级。"""
    if similarity >= 0.8:
        return "high"
    elif similarity >= 0.6:
        return "medium"
    else:
        return "low"


def _reduce_code_similarities(
    raw: Dict[Tuple[str, str], float], file_to_student: Dict[str, str]
) -> Dict[Tuple[str, str], float]:
    """把「文件路径对」相似度归约为「学生对」相似度（同一对取最大值）。

    Dolos 及降级方案都以文件路径为键；此处映射回学生身份，跳过同一学生的
    文件对，键统一为 ``tuple(sorted((s1, s2)))``。

    取最大值而非均值是刻意的：「十份文件里抄了一份」也是抄袭，摊薄成低分会漏检。
    它唯一的风险——一份教师下发的公共文件把所有人钉死在 100%——已在调用方由
    :func:`app.services.code_similarity.select_shared_code_files` 提前剔除。
    """
    reduced: Dict[Tuple[str, str], float] = {}
    for (file1, file2), sim in raw.items():
        s1 = file_to_student.get(file1)
        s2 = file_to_student.get(file2)
        if not s1 or not s2 or s1 == s2:
            continue
        key = tuple(sorted((s1, s2)))
        reduced[key] = max(reduced.get(key, 0.0), sim)
    return reduced


def _run_comparison(
    task_id: str,
    students: Dict[str, Dict],
    temp_dir: Path,
    code_threshold: float,
    report_threshold: float,
    code_weight: float,
    report_weight: float,
    template_sentences: Optional[set] = None,
) -> None:
    """对一组学生作业执行两两查重并落库（向量化，支撑大班规模）。

    ``students``: ``{student_id: {"name", "code_files": [...], "report_files": [...]}}``。
    - 报告先剔除模板公共句子（``template_sentences``）再比对，降低相似度虚高；
    - 报告向量批量获取、以 numpy 矩阵一次性算全对余弦；
    - 代码与报告统一以「学生对」为键，采用**双维度独立阈值**判定：
      代码或报告任一达到各自阈值即入库（纯代码高度雷同也能检出，不被综合分稀释）。

    比对段由 ``_COMPARISON_LOCK`` 串行化：Dolos 子进程与 numpy/difflib 计算会打满
    CPU 并抢占 GIL，多任务并行只会让所有任务都变慢，还会挤掉 Web 线程的时间片。
    排队有 ``_COMPARISON_WAIT_SECONDS`` 上限，超时判失败而非无限期停在 processing。
    """
    from datetime import datetime

    student_ids = list(students.keys())
    n = len(student_ids)
    if n < 2:
        logger.warning("查重任务 %s：有效作业仅 %d 份，直接结束", task_id, n)
        db.update_plagiarism_task(
            task_id, status="completed", total_pairs=0,
            high_risk_count=0, medium_risk_count=0, low_risk_count=0,
            completed_at=datetime.now().isoformat(timespec="seconds"),
        )
        return
    logger.info("查重任务 %s：等待比对槽位（%d 份作业）", task_id, n)
    waited = time.monotonic()
    if not _COMPARISON_LOCK.acquire(timeout=_COMPARISON_WAIT_SECONDS):
        logger.error("查重任务 %s：排队超过 %d 秒仍未拿到比对槽位，判定失败",
                     task_id, _COMPARISON_WAIT_SECONDS)
        db.update_plagiarism_task(
            task_id, status="failed",
            error_msg=f"排队等待上一个查重任务超过 {_COMPARISON_WAIT_SECONDS // 60} 分钟，已放弃",
        )
        return
    try:
        logger.info("查重任务 %s：开始比对（排队 %.1fs）", task_id, time.monotonic() - waited)
        started = time.monotonic()
        _compare_and_persist(task_id, students, temp_dir, code_threshold, report_threshold,
                             code_weight, report_weight, template_sentences)
        logger.info("查重任务 %s：比对完成，耗时 %.1fs", task_id, time.monotonic() - started)
    finally:
        _COMPARISON_LOCK.release()


def _compare_and_persist(
    task_id: str,
    students: Dict[str, Dict],
    temp_dir: Path,
    code_threshold: float,
    report_threshold: float,
    code_weight: float,
    report_weight: float,
    template_sentences: Optional[set] = None,
) -> None:
    """实际的比对与落库逻辑，由 :func:`_run_comparison` 持锁调用。"""
    from datetime import datetime

    student_ids = list(students.keys())
    n = len(student_ids)
    idx = {sid: i for i, sid in enumerate(student_ids)}

    # ---- 代码相似度（Dolos，缺失降级）→ 学生对 → 矩阵 ----
    file_to_student: Dict[str, str] = {}
    all_code_files: List[str] = []
    for sid in student_ids:
        for code_file in students[sid].get("code_files", []):
            file_to_student[code_file] = sid
            all_code_files.append(code_file)
    # 整份公共文件剔除：教师统一下发的框架/头文件在任意两人之间都是 100% 命中，
    # 而学生对的代码相似度取对内最大值，一份公共文件即可把全班两两钉死在 100%。
    code_texts = {f: read_file_text(f) for f in all_code_files}
    shared_files = code_similarity.select_shared_code_files(code_texts, file_to_student)
    if shared_files:
        logger.info("查重任务 %s：剔除 %d 份跨学生完全相同的公共代码文件（教师下发框架）",
                    task_id, len(shared_files))
        all_code_files = [f for f in all_code_files if f not in shared_files]
    raw_code = run_dolos_code_check(all_code_files, temp_dir, code_texts) if all_code_files else {}
    code_pairs = _reduce_code_similarities(raw_code, file_to_student)

    code_matrix = np.zeros((n, n), dtype=float)
    for (s1, s2), sim in code_pairs.items():
        if s1 in idx and s2 in idx:
            i, j = idx[s1], idx[s2]
            code_matrix[i, j] = code_matrix[j, i] = sim

    # ---- 报告文本（去模板/样板）+ 批量嵌入 → 全对余弦矩阵 ----
    raw_reports: Dict[str, str] = {}
    for sid in student_ids:
        for report_file in students[sid].get("report_files", []):
            text = read_file_text(report_file)
            if text:
                raw_reports[sid] = text
                break
    # 样板句 = 模板文件句 ∪ 语料高频句（半数以上同学都写的套话，无需上传模板）
    boilerplate = build_boilerplate(raw_reports, template_sentences or set())
    report_texts: Dict[str, str] = {
        sid: (_strip_template(text, boilerplate) if boilerplate else text)
        for sid, text in raw_reports.items()
    }

    rep_sids = [sid for sid in student_ids if report_texts.get(sid, "").strip()]
    report_matrix = np.zeros((n, n), dtype=float)
    if len(rep_sids) >= 2:
        # 报告查重：字符 n-gram 词法重叠（本地、检测真实抄袭文字；
        # 不用语义嵌入，避免"同主题即高分"的误判，也不外发学生数据）
        rmat = _report_similarity_matrix([report_texts[sid] for sid in rep_sids])
        rpos = np.array([idx[sid] for sid in rep_sids])
        report_matrix[np.ix_(rpos, rpos)] = rmat

    # ---- 双维度独立判定：代码或报告任一达到各自阈值即标记 ----
    # combined 仅用于展示与风险分级参考，不再作为入库门槛，避免单一维度被加权稀释而漏检
    combined = code_matrix * code_weight + report_matrix * report_weight
    hit = (code_matrix >= code_threshold) | (report_matrix >= report_threshold)
    flagged = np.triu(hit, k=1)
    ii, jj = np.where(flagged)

    high_count = medium_count = low_count = 0
    pending: List[Dict[str, Any]] = []
    for i, j in zip(ii.tolist(), jj.tolist()):
        code_sim = float(code_matrix[i, j])
        report_sim = float(report_matrix[i, j])
        combined_sim = float(combined[i, j])
        # 风险分级按更高的单维度相似度，避免代码抄袭被综合分稀释成低风险
        risk_level = get_risk_level(max(code_sim, report_sim))
        if risk_level == "high":
            high_count += 1
        elif risk_level == "medium":
            medium_count += 1
        else:
            low_count += 1
        s1, s2 = student_ids[i], student_ids[j]
        pending.append({
            "task_id": task_id,
            "student1_id": s1,
            "student1_name": students[s1].get("name", s1),
            "student2_id": s2,
            "student2_name": students[s2].get("name", s2),
            "code_similarity": code_sim,
            "report_similarity": report_sim,
            "combined_similarity": combined_sim,
            "risk_level": risk_level,
        })

    # 一次事务写入全部命中对，避免逐对提交反复抢占 SQLite 写锁拖垮其他请求
    db.create_plagiarism_records(pending)
    logger.info(
        "查重任务 %s：%d 名学生 / %d 对，命中 %d 对（高 %d / 中 %d / 低 %d）",
        task_id, n, n * (n - 1) // 2, len(pending), high_count, medium_count, low_count,
    )

    db.update_plagiarism_task(
        task_id,
        status="completed",
        total_pairs=n * (n - 1) // 2,
        high_risk_count=high_count,
        medium_risk_count=medium_count,
        low_risk_count=low_count,
        completed_at=datetime.now().isoformat(timespec="seconds"),
    )


def recover_interrupted_tasks() -> None:
    """应用启动时回收上次进程残留的查重现场。

    查重跑在进程内的后台线程里，进程一旦退出（重启 / 崩溃 / 被 OOM killer 杀掉），
    任务既不会继续也不会被标记失败，只会永远停在 ``processing``；解压产生的临时
    目录（实测单次可达数万文件 / 1GB+）也不会被 ``finally`` 清掉。启动时这两类
    残留都可以安全回收——此刻不可能有任务正在运行。
    """
    import shutil

    revived = db.fail_stale_processing_tasks("服务重启导致任务中断，请重新发起查重")
    if revived:
        logger.warning("回收上次残留的查重任务 %d 个：%s", len(revived), ", ".join(revived))

    for leftover in settings.UPLOAD_DIR.glob("plagiarism_*"):
        if not leftover.is_dir():
            continue
        try:
            shutil.rmtree(leftover)
            logger.info("清理残留查重临时目录：%s", leftover)
        except Exception:
            logger.warning("残留查重临时目录清理失败：%s", leftover)


def process_plagiarism_task(task_id: str, file_path: str, assignment_id: str,
                            code_threshold: float = 0.75, report_threshold: float = 0.75,
                            code_weight: float = 0.4, report_weight: float = 0.6) -> None:
    """执行完整的查重任务（单个压缩包，内部按子目录区分学生）。

    同步函数：由 FastAPI BackgroundTasks 在线程池中执行，不占用事件循环，
    从而保证查重进行时接口（任务列表等）仍可正常响应。
    """
    import shutil

    logger.info("查重任务 %s：开始（单压缩包 %s）", task_id, file_path)
    zip_path = Path(file_path)
    if not zip_path.exists():
        logger.error("查重任务 %s：压缩包不存在 %s", task_id, file_path)
        db.update_plagiarism_task(task_id, status="failed", error_msg="文件不存在")
        return

    temp_dir = settings.UPLOAD_DIR / f"plagiarism_{task_id}"
    extract_dir = temp_dir / "extracted"

    try:
        temp_dir.mkdir(parents=True, exist_ok=True)
        extract_dir.mkdir(exist_ok=True)

        student_data = extract_zip(zip_path, extract_dir)
        # 组装统一的 students 结构（学生名即子目录名）
        students: Dict[str, Dict] = {
            sid: {
                "name": sid,
                "code_files": data.get("code_files", []),
                "report_files": data.get("report_files", []),
            }
            for sid, data in student_data.items()
        }

        _run_comparison(task_id, students, temp_dir, code_threshold, report_threshold,
                        code_weight, report_weight)

    except Exception as exc:
        logger.exception("查重任务 %s 失败", task_id)
        db.update_plagiarism_task(task_id, status="failed", error_msg=str(exc))
    finally:
        if temp_dir.exists():
            try:
                shutil.rmtree(temp_dir)
            except Exception:
                logger.warning("查重任务 %s：临时目录清理失败 %s", task_id, temp_dir)


def process_plagiarism_task_from_files(
    task_id: str,
    sources: List[Tuple[str, str, str]],
    code_threshold: float = 0.75,
    report_threshold: float = 0.75,
    code_weight: float = 0.4,
    report_weight: float = 0.6,
    template_path: Optional[str] = None,
) -> None:
    """从已上传的多份作业文件执行两两查重（文件=学生模型）。

    同步函数：由 FastAPI BackgroundTasks 在线程池中执行，不阻塞事件循环。
    ``sources``: ``[(student_id, student_name, zip_path), ...]``——每个 zip 视为一名
    学生的一份作业，解压后其中所有代码/报告文件都归属该学生。
    ``template_path``: 可选报告模板文件路径，用于剔除报告中的模板公共文字。
    """
    import shutil

    logger.info("查重任务 %s：开始（%d 份已上传作业）", task_id, len(sources))
    temp_dir = settings.UPLOAD_DIR / f"plagiarism_{task_id}"
    extract_root = temp_dir / "extracted"

    try:
        temp_dir.mkdir(parents=True, exist_ok=True)
        extract_root.mkdir(exist_ok=True)

        students: Dict[str, Dict] = {}
        for student_id, student_name, zip_path_str in sources:
            zip_path = Path(zip_path_str)
            if not zip_path.exists():
                logger.warning("查重任务 %s：跳过不存在的文件 %s", task_id, zip_path_str)
                continue
            student_dir = extract_root / student_id
            student_dir.mkdir(parents=True, exist_ok=True)
            try:
                code_files, report_files = extract_zip_flat(zip_path, student_dir)
            except Exception as exc:
                logger.warning("查重任务 %s：解压失败 %s（%s）", task_id, zip_path_str, exc)
                continue
            students[student_id] = {
                "name": student_name,
                "code_files": code_files,
                "report_files": report_files,
            }

        logger.info("查重任务 %s：解压完成，有效作业 %d 份", task_id, len(students))
        if len(students) < 2:
            db.update_plagiarism_task(
                task_id, status="failed", error_msg="有效作业不足 2 份，无法进行彼此查重"
            )
            return

        template_sentences = load_template_sentences(template_path)
        _run_comparison(task_id, students, temp_dir, code_threshold, report_threshold,
                        code_weight, report_weight, template_sentences)

    except Exception as exc:
        logger.exception("查重任务 %s 失败", task_id)
        db.update_plagiarism_task(task_id, status="failed", error_msg=str(exc))
    finally:
        if temp_dir.exists():
            try:
                shutil.rmtree(temp_dir)
            except Exception:
                logger.warning("查重任务 %s：临时目录清理失败 %s", task_id, temp_dir)
