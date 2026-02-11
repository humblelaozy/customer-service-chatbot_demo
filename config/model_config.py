"""
模型与向量方案配置。

- 意图识别 / 问答：DeepSeek（OpenAI 兼容）
- 知识库向量化：Qwen-Embedding（阿里云百炼 DashScope，OpenAI 兼容）
- 检索：SQLite + 向量库

API Key 输入方式（任选其一）：
  1. 推荐：在项目根目录建 .env 文件，写入：
     DEEPSEEK_API_KEY=sk-你的DeepSeek密钥
     DASHSCOPE_API_KEY=sk-你的百炼密钥
  2. 或终端里：export DEEPSEEK_API_KEY=sk-xxx 和 export DASHSCOPE_API_KEY=sk-xxx
  3. 或 IDE 运行配置里添加上述环境变量
"""

import os
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

# 自动从项目根目录加载 .env（若存在且已装 python-dotenv）
def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv
        root = Path(__file__).resolve().parent.parent
        load_dotenv(root / ".env")
    except ImportError:
        pass

_load_dotenv()


# ---------------------------------------------------------------------------
# 配置模型（可从 TOML 或环境变量加载）
# ---------------------------------------------------------------------------

class ChatModelConfig(BaseModel):
    """对话模型配置（DeepSeek：意图识别、问答、智能回答、QA 生成）。"""
    provider: str = "openai_compatible"
    api_key_env: str = "DEEPSEEK_API_KEY"
    base_url: str = "https://api.deepseek.com/v1"
    model: str = "deepseek-chat"
    temperature: float = 0.3
    max_tokens: int = 2048
    timeout: float = 60.0
    max_retries: int = 3

    def get_api_key(self) -> str:
        key = os.getenv(self.api_key_env)
        if not key:
            raise ValueError(f"请设置环境变量: {self.api_key_env}")
        return key


class EmbeddingModelConfig(BaseModel):
    """向量化模型配置（Qwen text-embedding-v4，阿里云百炼）。"""
    provider: str = "dashscope"
    api_key_env: str = "DASHSCOPE_API_KEY"
    base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    model: str = "text-embedding-v4"
    embedding_dim: int = 1024
    timeout: float = 30.0
    max_retries: int = 2

    def get_api_key(self) -> str:
        key = os.getenv(self.api_key_env)
        if not key:
            raise ValueError(f"请设置环境变量: {self.api_key_env}")
        return key


class VectorStoreConfig(BaseModel):
    """SQLite 向量库配置（检索用）。"""
    type: str = "sqlite"
    database_path: str = "data/vectors.db"
    table_name: str = "knowledge_embeddings"
    embedding_dim: int = 1024
    top_k: int = 5

    def resolve_path(self, base_dir: Optional[Path] = None) -> str:
        p = Path(self.database_path)
        if not p.is_absolute() and base_dir:
            p = base_dir / p
        return str(p)


class QAStoreConfig(BaseModel):
    """QA 库配置（员工端首轮检索）。"""
    type: str = "sqlite"
    database_path: str = "data/app.db"
    table_name: str = "qa_pairs"


class ModelConfig(BaseModel):
    """统一模型与向量配置。"""
    chat: ChatModelConfig = Field(default_factory=ChatModelConfig)
    embedding: EmbeddingModelConfig = Field(default_factory=EmbeddingModelConfig)
    vector_store: VectorStoreConfig = Field(default_factory=VectorStoreConfig)
    qa_store: QAStoreConfig = Field(default_factory=QAStoreConfig)


# ---------------------------------------------------------------------------
# 加载配置（支持 TOML + 环境变量覆盖）
# ---------------------------------------------------------------------------

def _load_toml(path: Path) -> dict:
    try:
        import tomllib
        with path.open("rb") as f:
            return tomllib.load(f)
    except ImportError:
        import toml
        with path.open("r", encoding="utf-8") as f:
            return toml.load(f)


def _flat_to_nested(flat: dict, prefix: str) -> dict:
    """把 TOML 的 [section] 转成嵌套 dict。"""
    result: dict = {}
    for key, value in flat.items():
        if "." in key:
            part, rest = key.split(".", 1)
            if part not in result:
                result[part] = {}
            result[part].update(_flat_to_nested({rest: value}, ""))
        else:
            result[key] = value
    return result


def load_model_config(
    config_path: Optional[Path] = None,
    base_dir: Optional[Path] = None,
) -> ModelConfig:
    """
    加载模型配置。优先从 TOML 读取，缺省则使用默认值。

    参数:
        config_path: 例如 config/models.toml；若为 None 则尝试默认路径。
        base_dir: 项目根目录，用于解析相对路径的 database_path。
    返回:
        ModelConfig
    """
    base_dir = base_dir or Path(__file__).resolve().parent.parent
    default_path = Path(__file__).resolve().parent / "models.toml"

    path = config_path or default_path
    if path.is_file():
        raw = _load_toml(path)
        # TOML 已有 [chat] [embedding] 等顶层 section
        return ModelConfig(
            chat=ChatModelConfig(**(raw.get("chat") or {})),
            embedding=EmbeddingModelConfig(**(raw.get("embedding") or {})),
            vector_store=VectorStoreConfig(**(raw.get("vector_store") or {})),
            qa_store=QAStoreConfig(**(raw.get("qa_store") or {})),
        )
    return ModelConfig()


# ---------------------------------------------------------------------------
# 与 pycore LLM 的对接：生成 DeepSeek 用的 LLMConfig
# ---------------------------------------------------------------------------

def get_chat_llm_config(config: Optional[ModelConfig] = None):
    """
    返回供 pycore OpenAIProvider 使用的 LLMConfig（DeepSeek）。

    用法:
        from pycore.integrations.llm import OpenAIProvider
        from config.model_config import get_chat_llm_config
        cfg = get_chat_llm_config()
        provider = OpenAIProvider(config=cfg)
    """
    from pycore.integrations.llm.base import LLMConfig

    c = config or load_model_config()
    chat = c.chat
    return LLMConfig(
        api_key=chat.get_api_key(),
        base_url=chat.base_url,
        model=chat.model,
        temperature=chat.temperature,
        max_tokens=chat.max_tokens,
        timeout=chat.timeout,
        max_retries=chat.max_retries,
    )


# ---------------------------------------------------------------------------
# Qwen 向量化客户端（OpenAI 兼容，DashScope base_url）
# ---------------------------------------------------------------------------

def get_embedding_client(config: Optional[ModelConfig] = None):
    """
    返回用于调 Qwen 向量化接口的 OpenAI 兼容客户端（阿里云百炼 DashScope）。

    用法:
        client = get_embedding_client()
        cfg = get_embedding_config()
        r = client.embeddings.create(model=cfg.model, input="要向量化的文本")
        vector = r.data[0].embedding
    """
    from openai import OpenAI

    c = config or load_model_config()
    emb = c.embedding
    return OpenAI(
        api_key=emb.get_api_key(),
        base_url=emb.base_url,
        timeout=emb.timeout,
    )


def get_embedding_config(config: Optional[ModelConfig] = None) -> EmbeddingModelConfig:
    """返回向量模型配置（模型名、维度等）。"""
    c = config or load_model_config()
    return c.embedding


def get_vector_store_config(
    config: Optional[ModelConfig] = None,
    base_dir: Optional[Path] = None,
) -> VectorStoreConfig:
    """返回向量库配置（SQLite 路径、表名、维度、top_k）。"""
    c = config or load_model_config()
    return c.vector_store


def get_qa_store_config(config: Optional[ModelConfig] = None) -> QAStoreConfig:
    """返回 QA 库配置。"""
    c = config or load_model_config()
    return c.qa_store


# 单例配置（按需加载）
_model_config: Optional[ModelConfig] = None


def get_model_config() -> ModelConfig:
    """获取全局模型配置（懒加载）。"""
    global _model_config
    if _model_config is None:
        _model_config = load_model_config()
    return _model_config
