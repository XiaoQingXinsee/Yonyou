"""
安全配置模块

支持从环境变量、配置文件读取敏感信息，防止硬编码密钥。
支持 ${ENV_VAR} 和 ${ENV_VAR:-default} 语法。
支持 .env 文件加载。
"""

from __future__ import annotations

import os
import re
import threading
from pathlib import Path
from typing import Any, Dict, Optional, Set

import yaml


# 正则表达式匹配 ${VAR} 或 ${VAR:-default}
_ENV_VAR_PATTERN = re.compile(r"\$\{([^}:]+)(?::-([^}]*))?\}")


# ============================================================
# .env 文件加载（与 utils.load_dotenv 保持一致）
# ============================================================

_DOTENV_LOADED: Set[str] = set()


def _load_dotenv(env_path: Optional[Path] = None) -> None:
    """
    加载 .env 文件中的环境变量。

    支持与 shell 兼容的语法：
    - KEY=value
    - KEY="value"
    - KEY='value'
    - 注释以 # 开头
    - 空行忽略
    - 支持 ${OTHER_VAR} 引用（已在 os.environ 中的变量）

    Args:
        env_path: .env 文件路径，默认在脚本目录的父目录（即技能根目录）
    """
    global _DOTENV_LOADED

    if env_path is None:
        skill_dir = Path(__file__).resolve().parent.parent
        env_path = skill_dir / ".env"

    env_path = Path(env_path)
    key = str(env_path.resolve())

    if key in _DOTENV_LOADED:
        return

    if not env_path.exists():
        return

    _DOTENV_LOADED.add(key)

    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()

        if not line or line.startswith("#"):
            continue

        if "=" not in line:
            continue

        k, _, v = line.partition("=")
        k = k.strip()
        v = v.strip()

        if not k:
            continue

        if len(v) >= 2:
            if (v[0] == '"' and v[-1] == '"') or (v[0] == "'" and v[-1] == "'"):
                v = v[1:-1]

        if k not in os.environ:
            def replace_ref(m: re.Match) -> str:
                ref_key = m.group(1)
                return os.environ.get(ref_key, "")

            v = re.sub(r"\$\{([^}:]+)(?::-([^}]*))?\}", replace_ref, v)
            os.environ[k] = v


class SecureConfigError(Exception):
    """安全配置相关异常"""
    pass


def _interpolate_env_vars(value: str) -> str:
    """
    替换字符串中的环境变量引用。

    支持格式:
        ${VAR}           - 环境变量，不存在则为空字符串
        ${VAR:-default}  - 环境变量，不存在则使用 default

    Args:
        value: 包含环境变量引用的字符串

    Returns:
        替换后的字符串

    Examples:
        >>> os.environ["API_KEY"] = "secret123"
        >>> _interpolate_env_vars("${API_KEY}")
        'secret123'
        >>> _interpolate_env_vars("${MISSING:-fallback}")
        'fallback'
        >>> _interpolate_env_vars("prefix/${API_KEY}/suffix")
        'prefix/secret123/suffix'
    """
    if not isinstance(value, str):
        return value

    def replacer(match: re.Match[str]) -> str:
        var_name = match.group(1)
        default_value = match.group(2) if match.group(2) is not None else ""
        return os.environ.get(var_name, default_value)

    return _ENV_VAR_PATTERN.sub(replacer, value)


def _walk_and_interpolate(obj: Any) -> Any:
    """递归遍历并替换对象中的环境变量引用"""
    if isinstance(obj, dict):
        return {k: _walk_and_interpolate(_interpolate_env_vars(v)) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_walk_and_interpolate(item) for item in obj]
    elif isinstance(obj, str):
        return _interpolate_env_vars(obj)
    return obj


class SecureConfigLoader:
    """
    安全配置加载器，支持环境变量插值和配置验证。

    Features:
        - 环境变量插值 (${VAR}, ${VAR:-default})
        - 配置验证 (必填字段、类型检查)
        - 敏感信息脱敏 (日志输出时隐藏密钥)
        - 配置热重载 (可选)
    """

    # 敏感字段名（匹配到这些字段时在日志中脱敏）
    SENSITIVE_KEYS: set[str] = {
        "password", "secret", "token", "key", "credential",
        "app_secret", "api_secret", "access_token", "private_key",
    }

    # 默认值定义
    DEFAULTS: Dict[str, Dict[str, Any]] = {
        "api": {
            "http_timeout_seconds": 120,
            "insecure_tls": False,
            "token_refresh_skew_seconds": 120,
            "token_fallback_ttl_seconds": 3500,
        },
        "output": {
            "write_entities_json": True,
            "strip_attribute_names": True,
        },
        "performance": {
            "max_concurrent_query_by_uri": 16,
            "max_concurrent_bills": 6,
            "max_concurrent_entities": 8,
            "max_reference_fields_expand": 30,
        },
        "rate_limit": {
            "enabled": False,
            "requests_per_second": 10.0,
            "burst_capacity": 20.0,
        },
        "cache": {
            "enabled": True,
            "ttl_seconds": 300.0,
            "max_entries": 1000,
        },
        "logging": {
            "level": "INFO",
        },
        "environment": {
            "name": "development",
            "debug": False,
        },
    }

    def __init__(
        self,
        config_path: str | Path,
        *,
        required_fields: Optional[list[str]] = None,
        validate_on_load: bool = True,
        enable_hot_reload: bool = False,
    ):
        """
        Args:
            config_path: 配置文件路径
            required_fields: 必填顶层字段列表
            validate_on_load: 加载时是否验证配置
            enable_hot_reload: 是否支持热重载
        """
        self._config_path = Path(config_path).expanduser().resolve()
        self._required_fields = set(required_fields or [])
        self._validate_on_load = validate_on_load
        self._enable_hot_reload = enable_hot_reload
        self._config: Dict[str, Any] = {}
        self._lock = threading.RLock()
        self._mtime: float = 0
        self._load()

    def _load(self) -> None:
        """加载并处理配置文件"""
        if not self._config_path.exists():
            raise SecureConfigError(f"配置文件不存在: {self._config_path}")

        # 先加载 .env 文件
        _load_dotenv()

        mtime = self._config_path.stat().st_mtime
        config_text = self._config_path.read_text(encoding="utf-8")

        raw_config = yaml.safe_load(config_text)
        if not isinstance(raw_config, dict):
            raise SecureConfigError("配置文件根元素必须是字典")

        self._config = _walk_and_interpolate(raw_config)
        self._mtime = mtime

        if self._validate_on_load:
            self.validate()

    def reload(self) -> None:
        """重新加载配置（支持热重载）"""
        with self._lock:
            self._load()

    def get(self, *keys: str, default: Any = None) -> Any:
        """
        获取嵌套配置值。

        Args:
            *keys: 嵌套键路径，如 ("api", "base_url")
            default: 默认值

        Returns:
            配置值或默认值

        Examples:
            >>> cfg.get("api", "base_url")
            'https://api.example.com'
            >>> cfg.get("database", "port", default=3306)
            3306
        """
        with self._lock:
            if self._enable_hot_reload and self._is_file_changed():
                self._load()

            value: Any = self._config
            for key in keys:
                if isinstance(value, dict):
                    value = value.get(key)
                    if value is None:
                        return default
                else:
                    return default
            return value if value is not None else default

    def get_with_defaults(self, *keys: str) -> Any:
        """
        获取配置值，不存在时使用默认值。

        Defaults 定义在 DEFAULTS 类属性中。
        """
        with self._lock:
            value = self.get(*keys)
            if value is not None:
                return value

            # 尝试从 DEFAULTS 获取
            section = keys[0] if keys else ""
            field = keys[-1] if keys else ""
            if section in self.DEFAULTS and field in self.DEFAULTS[section]:
                return self.DEFAULTS[section][field]
            return None

    def _is_file_changed(self) -> bool:
        """检查配置文件是否已修改"""
        try:
            return self._config_path.stat().st_mtime > self._mtime
        except OSError:
            return False

    def validate(self) -> None:
        """
        验证配置完整性。

        Raises:
            SecureConfigError: 配置验证失败
        """
        errors: list[str] = []

        # 检查必填字段
        for field in self._required_fields:
            if self.get(field) is None:
                errors.append(f"缺少必填配置: {field}")

        # API 配置验证
        api = self.get("api")
        if api is not None:
            if not self.get("api", "base_url"):
                errors.append("缺少 api.base_url")

        # request 配置验证
        req = self.get("request")
        if req is not None:
            if not self.get("request", "allbillname"):
                errors.append("缺少 request.allbillname")

        if errors:
            raise SecureConfigError("配置验证失败:\n  - " + "\n  - ".join(errors))

    def mask_sensitive(self, value: Any) -> Any:
        """
        对敏感值进行脱敏处理。

        用于日志输出，防止密钥泄露。
        """
        if isinstance(value, dict):
            return {k: self.mask_sensitive(v) if k.lower() not in self.SENSITIVE_KEYS else "***"
                    for k, v in value.items()}
        elif isinstance(value, list):
            return [self.mask_sensitive(item) for item in value]
        return value

    def to_safe_dict(self) -> Dict[str, Any]:
        """返回脱敏后的配置字典（用于日志）"""
        with self._lock:
            return self.mask_sensitive(self._config)

    @property
    def raw(self) -> Dict[str, Any]:
        """获取原始配置（未经脱敏）"""
        with self._lock:
            return self._config.copy()

    def __enter__(self) -> "SecureConfigLoader":
        return self

    def __exit__(self, *args: Any) -> None:
        pass


def load_secure_config(
    config_path: str | Path,
    *,
    required_fields: Optional[list[str]] = None,
) -> SecureConfigLoader:
    """
    便捷函数：加载安全配置。

    等价于 SecureConfigLoader(config_path, required_fields=required_fields)
    """
    return SecureConfigLoader(
        config_path,
        required_fields=required_fields,
        validate_on_load=True,
    )


# 环境变量快捷访问
def get_env(key: str, default: str = "", *, required: bool = False) -> str:
    """
    获取环境变量。

    Args:
        key: 环境变量名
        default: 默认值
        required: 是否必须存在

    Returns:
        环境变量值或默认值

    Raises:
        SecureConfigError: 当 required=True 且变量不存在时
    """
    value = os.environ.get(key, default)
    if required and not value:
        raise SecureConfigError(f"缺少必需的环境变量: {key}")
    return value