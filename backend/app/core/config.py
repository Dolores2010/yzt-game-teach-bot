"""全局配置。

所有路径均基于 ``pathlib.Path`` 动态计算，严禁硬编码绝对路径。
关键参数支持通过环境变量覆盖，方便不同机器/部署环境调整。
优先读取 .env 文件。
"""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    env_path = Path(__file__).resolve().parent.parent.parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)
except ImportError:
    pass


def _env_str(key: str, default: str) -> str:
    value = os.getenv(key)
    return value if value not in (None, "") else default


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, ""))
    except (TypeError, ValueError):
        return default


def _env_float(key: str, default: float) -> float:
    """读取浮点环境变量（支持小数，如 0.75）；缺失或非法时回退默认值。"""
    value = os.getenv(key)
    if value in (None, ""):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class Settings:
    """集中式配置对象（单例 ``settings``）。"""

    # ------- 基础路径（config.py -> core -> app -> backend 根目录）-------
    BASE_DIR: Path = Path(__file__).resolve().parent.parent.parent
    DATA_DIR: Path = Path(_env_str("YZT_DATA_DIR", str(BASE_DIR / "data"))).expanduser().resolve()
    UPLOAD_DIR: Path = DATA_DIR / "uploads"
    SQLITE_PATH: Path = DATA_DIR / "yzt.db"
    CHROMA_DIR: Path = DATA_DIR / "chroma"

    # ------- 远程大模型 API（OpenAI 兼容）-------
    # 密钥无默认值：必须由 backend/.env 提供（模板见 .env.example），
    # 硬编码密钥违反 CLAUDE.md 硬性约束「密钥不入库」。留空时 CHAT_BACKEND/
    # EMBEDDING_BACKEND 只能取 local。
    LLM_API_KEY: str = _env_str("LLM_API_KEY", "")
    LLM_BASE_URL: str = _env_str("LLM_BASE_URL", "https://ai-gateway.neusoft.edu.cn/v1")
    LLM_CHAT_MODEL: str = _env_str("LLM_CHAT_MODEL", "Qwen/Qwen3.5-9B")
    LLM_EMBED_MODEL: str = _env_str("LLM_EMBED_MODEL", "BAAI/bge-m3")
    LLM_TIMEOUT: int = _env_int("LLM_TIMEOUT", 120)  # 秒
    # 出校代理：东软网关是内网域名，校外需经跳板机（Tailscale 组网）转发，
    # 形如 http://user:pass@100.x.x.x:8899。留空表示直连（校园网内）。
    # 注意 httpx 默认会读系统 HTTP(S)_PROXY，本项目一律 trust_env=False 关闭该行为，
    # 只认此项，避免被机器上残留的翻墙代理劫持。
    LLM_PROXY: str = _env_str("LLM_PROXY", "")
    # 采样温度：答疑要求「忠于资料、不得编造」，故取低温以抑制发散；
    # 上调会显著增加模型自由发挥（编造）的概率，不建议超过 0.4。
    LLM_TEMPERATURE: float = _env_float("LLM_TEMPERATURE", 0.2)
    # local: answer with relevant excerpts from indexed materials; remote: LLM API;
    # auto: try the LLM API and fall back to local excerpts on connection errors.
    #
    # 默认值随 LLM_API_KEY 走：配了密钥即说明部署方希望用大模型，缺省就该是 auto。
    # 曾经无条件默认 local，导致「.env 里配了密钥但漏写 CHAT_BACKEND」时课堂小助手
    # 全程不调 LLM，只吐检索摘录（一条一条、不像人话），且没有任何报错可循——
    # 学校服务器上就栽在这里。没有密钥时远程必然调不通，仍默认 local。
    CHAT_BACKEND: str = _env_str("CHAT_BACKEND", "auto" if LLM_API_KEY else "local").lower()
    # local: deterministic offline character n-gram vectors; remote: LLM API;
    # auto: prefer remote and fall back to local when the gateway is unavailable.
    # 同上：向量库按「后端+维度」分集合，auto 下切换不会误删数据，可安全缺省。
    EMBEDDING_BACKEND: str = _env_str("EMBEDDING_BACKEND", "auto" if LLM_API_KEY else "local").lower()
    LOCAL_EMBEDDING_DIM: int = _env_int("LOCAL_EMBEDDING_DIM", 512)

    # ------- Ollama 本地大模型服务（备用）-------
    OLLAMA_BASE_URL: str = _env_str("OLLAMA_BASE_URL", "http://localhost:11434")
    EMBED_MODEL: str = _env_str("OLLAMA_EMBED_MODEL", "qwen3-embedding")
    CHAT_MODEL: str = _env_str("OLLAMA_CHAT_MODEL", "qwen2.5:7b-instruct")
    OLLAMA_TIMEOUT: int = _env_int("OLLAMA_TIMEOUT", 120)  # 秒

    # ------- 向量库（ChromaDB）-------
    CHROMA_COLLECTION: str = _env_str("CHROMA_COLLECTION", "course_materials")

    # ------- 认证（JWT）-------
    JWT_SECRET: str = _env_str("JWT_SECRET", "yzt-meta-agent-dev-secret-change-in-prod")
    JWT_EXPIRE_HOURS: int = _env_int("JWT_EXPIRE_HOURS", 24 * 7)
    # 认证中间件的独立线程池：认证查询不能占用路由线程池，否则每个请求要
    # 「认证 + 业务」两个线程配额，高并发下吞吐直接腰斩。
    AUTH_THREADS: int = _env_int("AUTH_THREADS", 8)

    # ------- SQLite 并发参数 -------
    # 多学生同时提交时写操作会短暂争抢；WAL 下读写互不阻塞，busy_timeout
    # 用于吸收瞬时写冲突（单位毫秒）。
    SQLITE_BUSY_TIMEOUT_MS: int = _env_int("SQLITE_BUSY_TIMEOUT_MS", 30000)
    # 页缓存（MB）。大班级看板会反复扫描 level_progress，缓存命中率影响明显。
    SQLITE_CACHE_MB: int = _env_int("SQLITE_CACHE_MB", 64)
    # 连接池：同步路由在线程池并发执行，池大小需与之匹配。
    DB_POOL_SIZE: int = _env_int("DB_POOL_SIZE", 20)
    DB_MAX_OVERFLOW: int = _env_int("DB_MAX_OVERFLOW", 20)
    DB_POOL_TIMEOUT: int = _env_int("DB_POOL_TIMEOUT", 15)

    # ------- RAG / 文本切分（Chunking）-------
    # 单个切片 token 控制区间：500 ~ 800
    CHUNK_MIN_TOKENS: int = _env_int("CHUNK_MIN_TOKENS", 500)
    CHUNK_MAX_TOKENS: int = _env_int("CHUNK_MAX_TOKENS", 800)
    TOP_K: int = _env_int("RAG_TOP_K", 6)
    # 混合检索参数：意图拆解（LLM 拆子查询 + 抽关键词）-> 语义通道 + 字面通道 -> RRF 融合
    RAG_SUBQUERY_MAX: int = _env_int("RAG_SUBQUERY_MAX", 3)  # 子查询条数上限
    RAG_KEYWORD_MAX: int = _env_int("RAG_KEYWORD_MAX", 4)  # 字面关键词个数上限
    # RRF 平滑常数：score = Σ 1/(k + rank)。只用排名不用分数，
    # 从而规避「语义余弦分」与「字面命中」量纲不可比的问题。60 为检索领域惯用值。
    RAG_FUSION_K: int = _env_int("RAG_FUSION_K", 60)
    # 意图拆解超时（秒）。它是一次阻塞的 LLM 往返，超时即退化为
    # 「原问题单查询 + 正则抽关键词」，保证网关抖动时检索仍可用。
    RAG_INTENT_TIMEOUT: int = _env_int("RAG_INTENT_TIMEOUT", 20)
    # 忠实度下限：LLM 润色后的回答对检索上下文的字面覆盖率若低于此值，
    # 判定为「可能脱离原材料」，在回答末尾追加告警（不拦截回答本身）。
    # 0.45 由离线标定得出：忠实改写/跨切片整合落在 0.51~0.63，整段编造与半真半编
    # 落在 0.10~0.36，取中间空档。宁松不紧——误报比漏报更伤体验。
    RAG_GROUNDING_MIN: float = _env_float("RAG_GROUNDING_MIN", 0.45)

    # ------- 支持解析的文件类型 -------
    # 语义是「会尝试解析并入库」，不是「保证能解析」：真实格式由文件内容嗅探决定
    # （见 document_processor.sniff_format），扩展名只作兜底。
    # .doc / .ppt 在列是因为教务系统导出的这类文件大多是 HTML / RTF 换了个后缀，
    # 能正常解析；确属 Office 97-2003 二进制的会给出「请另存为 .docx」的明确提示。
    SUPPORTED_EXTENSIONS = {
        ".pdf", ".docx", ".pptx", ".xlsx", ".xls",
        ".doc", ".ppt", ".htm", ".html", ".txt", ".md", ".csv",
    }
    # 表格类文件每个工作表最多索引的行数：防止一份十万行台账把向量库刷爆
    SHEET_MAX_ROWS: int = _env_int("SHEET_MAX_ROWS", 2000)

    # ------- 查重配置 -------
    # 判定采用「双维度独立阈值」：代码相似度或报告相似度任一达到各自阈值即标记，
    # 从而保证「仅代码题参与查重」时纯代码高度雷同也能被检出（不会被综合加权稀释）。
    PLAGIARISM_CODE_THRESHOLD: float = _env_float("PLAGIARISM_CODE_THRESHOLD", 0.75)  # 代码维度独立判定阈值
    PLAGIARISM_REPORT_THRESHOLD: float = _env_float("PLAGIARISM_REPORT_THRESHOLD", 0.75)  # 报告维度独立判定阈值
    # 综合重复率：仅用于展示与风险分级参考，不再作为唯一入库门槛
    PLAGIARISM_THRESHOLD: float = _env_float("PLAGIARISM_THRESHOLD", 0.70)
    PLAGIARISM_CODE_WEIGHT: float = _env_float("PLAGIARISM_CODE_WEIGHT", 0.40)  # 综合分-代码权重
    PLAGIARISM_REPORT_WEIGHT: float = _env_float("PLAGIARISM_REPORT_WEIGHT", 0.60)  # 综合分-报告权重
    PLAGIARISM_CHUNK_SIZE: int = _env_int("PLAGIARISM_CHUNK_SIZE", 500)  # 报告文本切分大小
    PLAGIARISM_TOP_K: int = _env_int("PLAGIARISM_TOP_K", 5)  # 报告相似度检索 Top-K
    # 去模板：文档频率≥该比例即视为样板自动剔除（无需上传模板）。
    # 报告端作用于「句子」，代码端作用于「代码行」。
    PLAGIARISM_BOILERPLATE_DF: float = _env_float("PLAGIARISM_BOILERPLATE_DF", 0.50)
    # 整份代码文件的剔除阈值，单独设且**必须显著更高**：教师统一下发的框架文件几乎
    # 人手一份（≈100%），而「一半人交了同一份文件」更可能是抄袭而非样板——按 0.50
    # 去剔除会把最硬的抄袭证据当样板删掉。0.90 只拿掉全班普遍持有的公共文件。
    PLAGIARISM_SHARED_FILE_DF: float = _env_float("PLAGIARISM_SHARED_FILE_DF", 0.90)
    # 报告句与样板句的模糊匹配阈值（字符 shingle Jaccard），≥该值即视为样板剔除
    PLAGIARISM_TEMPLATE_FUZZY: float = _env_float("PLAGIARISM_TEMPLATE_FUZZY", 0.75)
    # 同时运行的查重任务数。Dolos 子进程 + numpy 属 CPU 密集型，开太多只会
    # 互相拖慢；默认 2，让两位教师各跑一个任务而不必排到天荒地老。
    PLAGIARISM_MAX_CONCURRENCY: int = max(1, _env_int("PLAGIARISM_MAX_CONCURRENCY", 2))

    # ------- Dolos CLI 配置 -------
    DOLOS_PATH: str = _env_str("DOLOS_PATH", "dolos")  # 原生 Dolos CLI 路径（非 Docker 模式）
    DOLOS_TIMEOUT: int = _env_int("DOLOS_TIMEOUT", 300)  # Dolos 执行超时（秒）
    # 优先通过 Docker 运行 Dolos（dolos-cli 镜像）；不可用时自动降级字符相似度
    DOLOS_USE_DOCKER: bool = _env_str("DOLOS_USE_DOCKER", "true").lower() in ("1", "true", "yes")
    DOLOS_DOCKER_IMAGE: str = _env_str("DOLOS_DOCKER_IMAGE", "ghcr.io/dodona-edu/dolos-cli:latest")
    DOCKER_PATH: str = _env_str("DOCKER_PATH", "docker")  # docker 可执行文件

    # ------- 代码题批阅智能体 -------
    # 总开关。关闭后代码题只生成待批阅记录，完全退回人工批阅（与引入智能体前一致）。
    GRADING_AI_ENABLED: bool = _env_str("GRADING_AI_ENABLED", "true").lower() in ("1", "true", "yes")
    # 自动定分的置信度下限。智能体自评低于此值即主动流转教师，不落分。
    # 0.75 偏保守：教学场景里「误判一个分」的代价远高于「多让教师看一眼」。
    GRADING_AUTO_CONFIDENCE: float = _env_float("GRADING_AUTO_CONFIDENCE", 0.75)
    # 单次评判的 LLM 超时（秒）。批阅走后台任务，可比答疑宽松；超时即流转教师。
    GRADING_AGENT_TIMEOUT: int = _env_int("GRADING_AGENT_TIMEOUT", 60)
    # 同题他人相似度红旗阈值，与 PLAGIARISM_CODE_THRESHOLD 同口径。
    # 命中即强制流转：学术诚信判定涉及处分，绝不能由模型定夺。
    GRADING_PEER_SIMILARITY_MAX: float = _env_float("GRADING_PEER_SIMILARITY_MAX", 0.75)
    # 学生代码相对 codeTemplate 的最小差异度。低于此值说明基本没在模板上动手，
    # 视为未作答，强制流转教师（而非直接判 0，避免模板本身写得很满时误伤）。
    GRADING_TEMPLATE_DIFF_MIN: float = _env_float("GRADING_TEMPLATE_DIFF_MIN", 0.15)

    # ------- 每日巡检智能体 -------
    # 总开关。关闭后既不定时巡检，也不允许手动触发；已产生的决策日志仍可查看。
    PATROL_ENABLED: bool = _env_str("PATROL_ENABLED", "true").lower() in ("1", "true", "yes")
    # 每日巡检时刻（服务器本地时间，0~23）。进程未在该时刻启动时，下一次启动会补跑当天。
    PATROL_DAILY_HOUR: int = _env_int("PATROL_DAILY_HOUR", 2)
    # 调度器轮询间隔（秒）。30 秒级即可，巡检本身是分钟级操作，不需要更密。
    PATROL_TICK_SECONDS: int = _env_int("PATROL_TICK_SECONDS", 300)
    # 统计窗口：最近 N 天 vs 再往前 N 天。用户示例「从 80% 掉到 30%」即落在此口径。
    PATROL_LOOKBACK_DAYS: int = _env_int("PATROL_LOOKBACK_DAYS", 7)
    # 班级样本下限：太小的班级比例抖动大，不做异常判定（仅记录运行统计）。
    PATROL_MIN_CLASS_SIZE: int = _env_int("PATROL_MIN_CLASS_SIZE", 3)
    # 提交率下滑：前窗口 ≥ PREV_MIN，且同时满足「绝对降幅 ≥ DROP_ABS」与
    # 「近期 ≤ 前窗口 × DROP_RATIO」，避免 95%→70% 这类正常波动被误报。
    PATROL_DROP_ABS: float = _env_float("PATROL_DROP_ABS", 0.30)
    PATROL_DROP_RATIO: float = _env_float("PATROL_DROP_RATIO", 0.50)
    PATROL_DROP_PREV_MIN: float = _env_float("PATROL_DROP_PREV_MIN", 0.50)
    # 尝试次数尖峰 / 错题率：人均尝试 ≥ SPIKE，或已判分尝试 ≥ MIN_SAMPLES
    # 且错误率 ≥ ERROR_RATE。
    PATROL_ATTEMPT_SPIKE: float = _env_float("PATROL_ATTEMPT_SPIKE", 3.0)
    PATROL_ERROR_RATE: float = _env_float("PATROL_ERROR_RATE", 0.60)
    # 代码题低分：已判分样本 ≥ MIN_SAMPLES，且低分（< 满分 × LOW_SCORE_RATE）占比 ≥ 50%。
    PATROL_LOW_SCORE_RATE: float = _env_float("PATROL_LOW_SCORE_RATE", 0.60)
    PATROL_MIN_SAMPLES: int = _env_int("PATROL_MIN_SAMPLES", 5)
    # 落后学生：窗口内零尝试，且基础关完成率低于此值。
    PATROL_RISK_PROGRESS: float = _env_float("PATROL_RISK_PROGRESS", 0.40)
    # 单次运行的动作与异常上限，防止异常风暴把一次巡检拖成几十条通知。
    PATROL_MAX_ACTIONS: int = _env_int("PATROL_MAX_ACTIONS", 6)
    PATROL_MAX_FINDINGS: int = _env_int("PATROL_MAX_FINDINGS", 20)
    # 资料推送单次最多覆盖的学生数（本地发送，不涉及外部服务）。
    PATROL_PUSH_MAX_STUDENTS: int = _env_int("PATROL_PUSH_MAX_STUDENTS", 20)
    # 同一异常 + 同一动作的冷却时长：期内重复规划会被标记 skipped，避免天天轰炸。
    PATROL_ACTION_COOLDOWN_HOURS: int = _env_int("PATROL_ACTION_COOLDOWN_HOURS", 72)
    # 规划时回看的最近运行数（记忆）。
    PATROL_MEMORY_RUNS: int = _env_int("PATROL_MEMORY_RUNS", 5)
    # 规划单次 LLM 超时（秒）；超时即退化为规则规划，巡检本身不失败。
    PATROL_AGENT_TIMEOUT: int = _env_int("PATROL_AGENT_TIMEOUT", 60)
    # 单次巡检的最长执行时长（分钟）。超时按失败收尾并释放运行锁，
    # 避免某一步卡死（向量库/网关）把调度器和「立即巡检」永久挂住。
    PATROL_RUN_TIMEOUT_MINUTES: int = _env_int("PATROL_RUN_TIMEOUT_MINUTES", 30)
    # 定时巡检每天最多尝试次数。失败后允许当天补跑，但必须有上限——
    # 否则「失败即释放当天槽位」会让调度器每 5 分钟重跑一次，直到当天结束。
    PATROL_MAX_DAILY_ATTEMPTS: int = _env_int("PATROL_MAX_DAILY_ATTEMPTS", 2)
    # 规划是否允许调用大模型。关闭时始终走确定性规则（离线/答辩演示可用）。
    PATROL_LLM_ENABLED: bool = _env_str("PATROL_LLM_ENABLED", "true").lower() in ("1", "true", "yes")

    # ------- 代码文件扩展名 -------
    CODE_EXTENSIONS = {".py", ".java", ".cpp", ".c", ".js", ".ts", ".html", ".css", ".go", ".rs"}

    def ensure_dirs(self) -> None:
        """确保运行时所需目录存在（幂等）。"""
        for directory in (self.DATA_DIR, self.UPLOAD_DIR, self.CHROMA_DIR):
            directory.mkdir(parents=True, exist_ok=True)


settings = Settings()
