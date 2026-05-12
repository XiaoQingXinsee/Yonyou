"""secure_config 模块测试"""

import os
import pytest
from pathlib import Path
import tempfile
import yaml

from secure_config import (
    _interpolate_env_vars,
    _walk_and_interpolate,
    SecureConfigLoader,
    SecureConfigError,
    get_env,
)


class TestEnvVarInterpolation:
    """环境变量插值测试"""

    def test_simple_var(self, monkeypatch):
        monkeypatch.setenv("TEST_VAR", "hello")
        assert _interpolate_env_vars("${TEST_VAR}") == "hello"

    def test_var_with_default(self, monkeypatch):
        monkeypatch.delenv("NONEXISTENT_VAR", raising=False)
        assert _interpolate_env_vars("${NONEXISTENT_VAR:-default}") == "default"

    def test_var_with_empty_default(self, monkeypatch):
        monkeypatch.delenv("NONEXISTENT_VAR2", raising=False)
        assert _interpolate_env_vars("${NONEXISTENT_VAR2}") == ""

    def test_embedded_var(self, monkeypatch):
        monkeypatch.setenv("BASE", "prefix")
        assert _interpolate_env_vars("prefix/${BASE}/suffix") == "prefix/prefix/suffix"

    def test_multiple_vars(self, monkeypatch):
        monkeypatch.setenv("A", "1")
        monkeypatch.setenv("B", "2")
        assert _interpolate_env_vars("${A}-${B}") == "1-2"

    def test_non_string_returns_same(self):
        assert _interpolate_env_vars(123) == 123
        assert _interpolate_env_vars(None) is None
        assert _interpolate_env_vars(["${VAR}"]) == ["${VAR}"]  # 不递归处理列表元素


class TestWalkAndInterpolate:
    """递归遍历插值测试"""

    def test_dict_interpolation(self, monkeypatch):
        monkeypatch.setenv("KEY1", "value1")
        result = _walk_and_interpolate({"a": "${KEY1}", "b": "static"})
        assert result == {"a": "value1", "b": "static"}

    def test_nested_dict(self, monkeypatch):
        monkeypatch.setenv("NESTED", "deep")
        result = _walk_and_interpolate({"outer": {"inner": "${NESTED}"}})
        assert result == {"outer": {"inner": "deep"}}

    def test_list_interpolation(self, monkeypatch):
        monkeypatch.setenv("ITEM", "replaced")
        result = _walk_and_interpolate(["${ITEM}", "static"])
        assert result == ["replaced", "static"]


class TestSecureConfigLoader:
    """配置加载器测试"""

    def test_load_config_with_env_vars(self, monkeypatch):
        monkeypatch.setenv("TEST_API_KEY", "secret123")
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump({"api": {"app_key": "${TEST_API_KEY}", "base_url": "http://test"}}, f)
            f.flush()
            cfg = SecureConfigLoader(f.name)
            assert cfg.get("api", "app_key") == "secret123"
            Path(f.name).unlink()

    def test_missing_config_file(self):
        with pytest.raises(SecureConfigError, match="配置文件不存在"):
            SecureConfigLoader("/nonexistent/path.yaml")

    def test_validate_required_fields(self, monkeypatch):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump({"api": {}}, f)
            f.flush()
            cfg = SecureConfigLoader(f.name, required_fields=["api"], validate_on_load=False)
            # api 存在但 base_url 缺失会触发验证错误
            with pytest.raises(SecureConfigError, match="api.base_url"):
                cfg.validate()
            Path(f.name).unlink()

    def test_mask_sensitive(self, monkeypatch):
        with tempfile.NamedTemporaryFile(mode='w', suffix='.yaml', delete=False) as f:
            yaml.dump({
                "api": {
                    "base_url": "http://test",
                    "app_key": "visible",
                    "app_secret": "secret123"
                }
            }, f)
            f.flush()
            cfg = SecureConfigLoader(f.name)
            safe = cfg.to_safe_dict()
            assert safe["api"]["app_key"] == "visible"
            assert safe["api"]["app_secret"] == "***"
            Path(f.name).unlink()


class TestGetEnv:
    """环境变量快捷函数测试"""

    def test_get_with_default(self, monkeypatch):
        monkeypatch.setenv("NONEXISTENT", "deleted")
        monkeypatch.delenv("NONEXISTENT", raising=False)
        assert get_env("NONEXISTENT", "default") == "default"

    def test_get_existing(self, monkeypatch):
        monkeypatch.setenv("EXISTING", "value")
        assert get_env("EXISTING") == "value"

    def test_required_missing(self, monkeypatch):
        monkeypatch.delenv("REQUIRED_VAR", raising=False)
        with pytest.raises(SecureConfigError, match="缺少必需的环境变量"):
            get_env("REQUIRED_VAR", required=True)
