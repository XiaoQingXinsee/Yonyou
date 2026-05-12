#!/usr/bin/env python3
"""
工具函数单元测试
"""
import os
import sys
from pathlib import Path

# 添加父目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from utils import (
    _first_non_empty,
    _text,
    ExitCode,
    get_progress_bar,
    parse_doc_fields,
    resolve_env_vars,
    safe_filename,
    truncate_sql,
    validate_api_config,
    validate_database_config,
    validate_required_fields,
)


class TestText:
    """_text 函数测试"""

    def test_text_from_dict(self):
        """测试从字典获取文本"""
        node = {"name": "test", "value": 123}
        assert _text(node, "name") == "test"
        assert _text(node, "value") == "123"

    def test_text_from_none(self):
        """测试 None 输入"""
        assert _text(None, "name") is None

    def test_text_missing_field(self):
        """测试缺失字段"""
        node = {"name": "test"}
        assert _text(node, "missing") is None

    def test_text_bool_handling(self):
        """测试布尔值处理"""
        node = {"flag": True, "flag2": False}
        assert _text(node, "flag") == "true"
        assert _text(node, "flag2") == "false"

    def test_text_nested_object(self):
        """测试嵌套对象（应返回 None）"""
        node = {"nested": {"key": "value"}}
        assert _text(node, "nested") is None

    def test_text_list_handling(self):
        """测试列表处理（应返回 None）"""
        node = {"items": [1, 2, 3]}
        assert _text(node, "items") is None


class TestFirstNonEmpty:
    """_first_non_empty 函数测试"""

    def test_first_non_empty_found(self):
        """测试找到第一个非空值"""
        assert _first_non_empty(None, "", "value", "other") == "value"

    def test_first_non_empty_all_none(self):
        """测试全部为 None"""
        assert _first_non_empty(None, None) is None

    def test_first_non_empty_first_valid(self):
        """测试第一个就是有效值"""
        assert _first_non_empty("first", "second") == "first"

    def test_first_non_empty_whitespace_only(self):
        """测试只有空白字符"""
        assert _first_non_empty("  ", "\t", "valid") == "valid"

    def test_first_non_empty_empty_string(self):
        """测试空字符串"""
        assert _first_non_empty("") is None


class TestParseDocFields:
    """parse_doc_fields 函数测试"""

    def test_parse_single_field(self):
        """测试解析单个字段"""
        assert parse_doc_fields("单据编号") == ["单据编号"]

    def test_parse_multiple_fields(self):
        """测试解析多个字段"""
        result = parse_doc_fields("单据编号,客户,金额")
        assert len(result) == 3
        assert "单据编号" in result
        assert "客户" in result
        assert "金额" in result

    def test_parse_with_whitespace(self):
        """测试解析带空白字符"""
        result = parse_doc_fields("  字段1  ,  字段2  ")
        assert result == ["字段1", "字段2"]

    def test_parse_empty_string(self):
        """测试空字符串"""
        assert parse_doc_fields("") == []

    def test_parse_none(self):
        """测试 None"""
        assert parse_doc_fields(None) == []

    def test_parse_only_whitespace(self):
        """测试只有空白"""
        assert parse_doc_fields("   ") == []


class TestSafeFilename:
    """safe_filename 函数测试"""

    def test_safe_filename_normal(self):
        """测试正常文件名"""
        assert safe_filename("销售订单") == "销售订单"

    def test_safe_filename_with_windows_chars(self):
        """测试包含 Windows 非法字符"""
        assert safe_filename("file:name") == "file_name"
        assert safe_filename('file*"<>|') == "file_____"  # * " < > | 替换为 _
        assert safe_filename("path/to/file") == "path_to_file"

    def test_safe_filename_empty(self):
        """测试空字符串"""
        assert safe_filename("") == "unnamed"
        assert safe_filename("   ") == "unnamed"


class TestTruncateSql:
    """truncate_sql 函数测试"""

    def test_truncate_short_sql(self):
        """测试短 SQL 不截断"""
        sql = "SELECT * FROM table"
        assert truncate_sql(sql) == sql

    def test_truncate_long_sql(self):
        """测试长 SQL 截断"""
        sql = "SELECT " + "a" * 20000
        result = truncate_sql(sql)
        assert len(result) < len(sql)
        assert result.endswith("[truncated for output]")

    def test_truncate_respects_max_len(self):
        """测试截断尊重最大长度"""
        sql = "SELECT " + "a" * 500
        result = truncate_sql(sql, max_len=100)
        assert len(result) == 100 + len("\n... [truncated for output]")


class TestResolveEnvVars:
    """resolve_env_vars 函数测试"""

    def test_resolve_simple_var(self):
        """测试简单变量解析"""
        os.environ["TEST_VAR"] = "test_value"
        result = resolve_env_vars("${TEST_VAR}")
        assert result == "test_value"
        del os.environ["TEST_VAR"]

    def test_resolve_var_with_default(self):
        """测试带默认值的变量"""
        result = resolve_env_vars("${NONEXISTENT:-default_value}")
        assert result == "default_value"

    def test_resolve_var_no_default(self):
        """测试无默认值的缺失变量"""
        result = resolve_env_vars("${NONEXISTENT}")
        assert result == ""

    def test_resolve_dict(self):
        """测试字典解析"""
        os.environ["TEST_DB_HOST"] = "localhost"
        result = resolve_env_vars({
            "host": "${TEST_DB_HOST}",
            "port": 3306
        })
        assert result["host"] == "localhost"
        assert result["port"] == 3306
        del os.environ["TEST_DB_HOST"]

    def test_resolve_list(self):
        """测试列表解析"""
        os.environ["ITEM1"] = "one"
        os.environ["ITEM2"] = "two"
        result = resolve_env_vars(["${ITEM1}", "${ITEM2}"])
        assert result == ["one", "two"]
        del os.environ["ITEM1"]
        del os.environ["ITEM2"]


class TestValidateRequiredFields:
    """validate_required_fields 函数测试"""

    def test_validate_all_present(self):
        """测试全部字段存在"""
        config = {
            "api": {"base_url": "http://example.com", "app_key": "key"},
            "request": {"allbillname": "销售订单"}
        }
        errors = validate_required_fields(
            config,
            {"api": ["base_url"], "request": ["allbillname"]}
        )
        assert errors == []

    def test_validate_missing_field(self):
        """测试缺失字段"""
        config = {
            "api": {"base_url": "http://example.com"},
            "request": {}
        }
        errors = validate_required_fields(
            config,
            {"api": ["base_url", "app_key"], "request": ["allbillname"]}
        )
        assert len(errors) > 0
        assert any("app_key" in e for e in errors)
        assert any("allbillname" in e for e in errors)


class TestValidateApiConfig:
    """validate_api_config 函数测试"""

    def test_validate_valid_config(self):
        """测试有效配置"""
        config = {
            "api": {
                "base_url": "https://c1pocpro.yonyoucloud.com/",
                "app_key": "key",
                "app_secret": "secret"
            },
            "request": {"allbillname": "销售订单"}
        }
        errors = validate_api_config(config)
        assert errors == []

    def test_validate_missing_api_fields(self):
        """测试缺失 API 字段"""
        config = {
            "api": {"base_url": "https://example.com/"},
            "request": {}
        }
        errors = validate_api_config(config)
        assert len(errors) > 0


class TestValidateDatabaseConfig:
    """validate_database_config 函数测试"""

    def test_validate_disabled_db(self):
        """测试禁用的数据库配置"""
        config = {
            "database": {"enabled": False}
        }
        errors = validate_database_config(config)
        assert errors == []

    def test_validate_missing_required(self):
        """测试缺失必需字段"""
        config = {
            "database": {
                "enabled": True,
                "driver": "mysql"
            }
        }
        errors = validate_database_config(config)
        assert len(errors) > 0


class TestExitCode:
    """ExitCode 常量测试"""

    def test_exit_codes_defined(self):
        """测试退出码已定义"""
        assert ExitCode.SUCCESS == 0
        assert ExitCode.CONFIG_ERROR == 1
        assert ExitCode.NETWORK_ERROR == 2
        assert ExitCode.VALIDATION_ERROR == 3
        assert ExitCode.FILE_ERROR == 4
        assert ExitCode.UNKNOWN_ERROR == 99


class TestGetProgressBar:
    """get_progress_bar 函数测试"""

    def test_progress_bar_creation(self):
        """测试进度条创建"""
        pbar = get_progress_bar(total=100, desc="测试")
        assert pbar is not None
        assert pbar.total == 100
        assert pbar.n == 0

    def test_progress_bar_update(self):
        """测试进度条更新"""
        pbar = get_progress_bar(total=100, desc="测试")
        pbar.update(50)
        assert pbar.n == 50

    def test_progress_bar_context_manager(self):
        """测试进度条上下文管理器"""
        with get_progress_bar(total=100, desc="测试") as pbar:
            pbar.update(50)
        assert pbar.n == 50


def run_tests():
    """运行所有测试"""
    import traceback

    test_classes = [
        TestText,
        TestFirstNonEmpty,
        TestParseDocFields,
        TestSafeFilename,
        TestTruncateSql,
        TestResolveEnvVars,
        TestValidateRequiredFields,
        TestValidateApiConfig,
        TestValidateDatabaseConfig,
        TestExitCode,
        TestGetProgressBar,
    ]

    passed = 0
    failed = 0

    for test_class in test_classes:
        print(f"\n{'='*60}")
        print(f"测试类: {test_class.__name__}")
        print("="*60)

        instance = test_class()

        for name in dir(instance):
            if name.startswith("test_"):
                print(f"\n  测试: {name}")
                try:
                    getattr(instance, name)()
                    print(f"    [PASS]")
                    passed += 1
                except AssertionError as e:
                    print(f"    [FAIL] {e}")
                    failed += 1
                except Exception as e:
                    print(f"    [ERROR] {e}")
                    traceback.print_exc()
                    failed += 1

    print(f"\n{'='*60}")
    print(f"测试结果: {passed} 通过, {failed} 失败")
    print("="*60)

    return failed == 0


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
