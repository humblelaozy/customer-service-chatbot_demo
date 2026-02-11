"""
PyCore 配置系统。

提供线程安全、类型安全的配置管理，支持 TOML 格式。
"""

import os
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Generic, Optional, TypeVar, Union

from pydantic import BaseModel, Field

from pycore.core.exceptions import ConfigurationError

try:
    import tomllib
    _TOML_DECODE_ERROR = tomllib.TOMLDecodeError
except ImportError:
    tomllib = None
    _TOML_DECODE_ERROR = None  # type: ignore

T = TypeVar("T", bound=BaseModel)


class BaseSettings(BaseModel):
    """
    所有设置组的基础类。

    用法：
        class AppSettings(BaseSettings):
            debug: bool = False
            host: str = "localhost"
            port: int = 8000
    """

    class Config:
        extra = "ignore"  # 忽略未知字段
        frozen = False  # 允许创建后修改
        validate_default = True


class ConfigLoader(ABC):
    """抽象配置加载器。"""

    @abstractmethod
    def load(self, path: Path) -> dict[str, Any]:
        """从源加载配置。"""

    @abstractmethod
    def supports(self, path: Path) -> bool:
        """检查此加载器是否支持给定路径。"""


class TomlConfigLoader(ConfigLoader):
    """TOML 配置加载器（Python 3.11+ 用 tomllib，否则用 toml 包）。"""

    def supports(self, path: Path) -> bool:
        return path.suffix.lower() in (".toml",)

    def load(self, path: Path) -> dict[str, Any]:
        try:
            if tomllib is not None:
                with path.open("rb") as f:
                    data = tomllib.load(f)
            else:
                try:
                    import toml
                except ImportError:
                    raise ConfigurationError(
                        "TOML 配置需要 Python 3.11+ 或安装 toml 包: pip install toml",
                        config_path=str(path),
                    )
                with path.open("r", encoding="utf-8") as f:
                    data = toml.load(f)
            return data
        except FileNotFoundError:
            raise ConfigurationError(
                f"Configuration file not found: {path}",
                config_path=str(path),
            )
        except Exception as e:
            if _TOML_DECODE_ERROR and isinstance(e, _TOML_DECODE_ERROR):
                raise ConfigurationError(
                    f"Failed to parse TOML: {e}",
                    config_path=str(path),
                )
            if isinstance(e, ConfigurationError):
                raise
            if "toml" in type(e).__name__.lower() or "decode" in str(e).lower():
                raise ConfigurationError(
                    f"Failed to parse TOML: {e}",
                    config_path=str(path),
                )
            raise


class EnvConfigLoader(ConfigLoader):
    """环境变量配置加载器。"""

    def __init__(self, prefix: str = "PYCORE_"):
        self.prefix = prefix

    def supports(self, path: Path) -> bool:
        return False  # 始终作为补充使用

    def load(self, path: Path) -> dict[str, Any]:
        """从带前缀的环境变量加载。"""
        result: dict[str, Any] = {}
        for key, value in os.environ.items():
            if key.startswith(self.prefix):
                # 将 PYCORE_DATABASE_URL 转换为 database_url
                config_key = key[len(self.prefix) :].lower()
                result[config_key] = value
        return result


class ConfigManager(Generic[T]):
    """
    线程安全的配置管理器，使用单例模式。

    用法：
        class AppSettings(BaseSettings):
            debug: bool = False
            database_url: str

        # 初始化
        config = ConfigManager[AppSettings]()
        config.load(AppSettings, "config/app.toml")

        # 访问设置
        print(config.settings.debug)

        # 或使用单例
        config = ConfigManager.instance()
    """

    _instance: Optional["ConfigManager"] = None
    _lock = threading.Lock()
    _initialized = False

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not ConfigManager._initialized:
            with ConfigManager._lock:
                if not ConfigManager._initialized:
                    self._settings: Optional[T] = None
                    self._raw_config: dict[str, Any] = {}
                    self._loaders: list[ConfigLoader] = [
                        TomlConfigLoader(),
                    ]
                    self._env_loader = EnvConfigLoader()
                    self._config_path: Optional[Path] = None
                    ConfigManager._initialized = True

    @classmethod
    def instance(cls) -> "ConfigManager[T]":
        """获取单例实例。"""
        return cls()

    @classmethod
    def reset(cls) -> None:
        """重置单例实例（用于测试）。"""
        with cls._lock:
            cls._instance = None
            cls._initialized = False

    def register_loader(self, loader: ConfigLoader) -> "ConfigManager[T]":
        """注册自定义配置加载器。"""
        self._loaders.append(loader)
        return self

    def load(
        self,
        settings_class: type[T],
        config_path: Union[str, Path],
        *,
        profile: Optional[str] = None,
        use_env: bool = True,
    ) -> "ConfigManager[T]":
        """
        从文件加载配置。

        参数：
            settings_class: 设置的 Pydantic 模型类
            config_path: 配置文件路径
            profile: 可选的配置文件名称（例如 'dev', 'prod'）
            use_env: 是否使用环境变量覆盖
        """
        path = Path(config_path)

        # 查找合适的加载器
        loader = self._find_loader(path)
        if not loader:
            raise ConfigurationError(
                f"No loader available for file type: {path.suffix}",
                config_path=str(path),
            )

        # 加载原始配置
        self._raw_config = loader.load(path)
        self._config_path = path

        # 处理配置文件（例如 [dev], [prod]）
        config_data = self._apply_profile(self._raw_config, profile)

        # 使用环境变量覆盖
        if use_env:
            env_config = self._env_loader.load(path)
            config_data = self._merge_config(config_data, env_config)

        # 创建设置实例
        try:
            self._settings = settings_class(**config_data)
        except Exception as e:
            raise ConfigurationError(
                f"Failed to validate configuration: {e}",
                config_path=str(path),
            )

        return self

    def load_from_dict(
        self,
        settings_class: type[T],
        config_dict: dict[str, Any],
    ) -> "ConfigManager[T]":
        """从字典加载配置。"""
        try:
            self._settings = settings_class(**config_dict)
            self._raw_config = config_dict
        except Exception as e:
            raise ConfigurationError(f"Failed to validate configuration: {e}")
        return self

    @property
    def settings(self) -> T:
        """获取已加载的设置。"""
        if self._settings is None:
            raise ConfigurationError("Configuration not loaded. Call load() first.")
        return self._settings

    @property
    def raw(self) -> dict[str, Any]:
        """获取原始配置字典。"""
        return self._raw_config

    def get(self, key: str, default: Any = None) -> Any:
        """通过键获取原始配置值。"""
        return self._raw_config.get(key, default)

    def _find_loader(self, path: Path) -> Optional[ConfigLoader]:
        """查找支持给定路径的加载器。"""
        for loader in self._loaders:
            if loader.supports(path):
                return loader
        return None

    def _apply_profile(
        self, config: dict[str, Any], profile: Optional[str]
    ) -> dict[str, Any]:
        """应用配置配置文件。"""
        if not profile:
            return config

        if profile not in config:
            return config

        # 合并基础配置与配置文件
        base = {k: v for k, v in config.items() if not isinstance(v, dict)}
        profile_config = config.get(profile, {})
        return self._merge_config(base, profile_config)

    def _merge_config(
        self, base: dict[str, Any], override: dict[str, Any]
    ) -> dict[str, Any]:
        """深度合并两个配置。"""
        result = base.copy()
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._merge_config(result[key], value)
            else:
                result[key] = value
        return result


# 便捷函数
def get_config() -> ConfigManager:
    """获取全局配置管理器实例。"""
    return ConfigManager.instance()
