#!/usr/bin/env python3
"""
元数据解析模块单元测试
"""
import json
import sys
from pathlib import Path

# 添加父目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from metadata_parse import (
    AttributeInfo,
    BizTableGroup,
    EnumItem,
    parse,
    parse_json_str,
)


class TestMetadataParse:
    """元数据解析测试"""

    @classmethod
    def setup_class(cls):
        """加载测试数据"""
        fixture_path = Path(__file__).parent / "fixtures" / "sample_metadata.json"
        with fixture_path.open("r", encoding="utf-8") as f:
            cls.sample_data = json.load(f)

    def test_parse_returns_list(self):
        """测试 parse 返回列表"""
        result = parse(self.sample_data)
        assert isinstance(result, list), "parse 应返回列表"

    def test_parse_finds_table_groups(self):
        """测试解析找到表分组"""
        result = parse(self.sample_data)
        assert len(result) > 0, "应至少找到一个表分组"

    def test_biz_table_group_has_required_fields(self):
        """测试 BizTableGroup 包含必需字段"""
        result = parse(self.sample_data)
        group = result[0]
        assert hasattr(group, "table_name"), "应有 table_name 属性"
        assert hasattr(group, "bill_name"), "应有 bill_name 属性"
        assert hasattr(group, "attributes"), "应有 attributes 属性"

    def test_attributes_extracted(self):
        """测试属性被正确提取"""
        result = parse(self.sample_data)
        for group in result:
            for attr in group.attributes:
                assert hasattr(attr, "display_name"), "属性应有 display_name"
                assert hasattr(attr, "db_column_name"), "属性应有 db_column_name"

    def test_parse_json_str_convenience(self):
        """测试 parse_json_str 便捷函数"""
        json_str = json.dumps(self.sample_data, ensure_ascii=False)
        result = parse_json_str(json_str)
        assert isinstance(result, list), "parse_json_str 应返回列表"
        assert len(result) > 0, "应至少找到一个表分组"

    def test_enum_items_parsing(self):
        """测试枚举项解析"""
        data_with_enum = {
            "data": {
                "tableName": "test_table",
                "displayName": "测试表",
                "attributes": [
                    {
                        "name": "status",
                        "displayName": "状态",
                        "columnName": "status",
                        "type": {
                            "name": "enum",
                            "items": [
                                {"code": "0", "name": "待审批"},
                                {"code": "1", "name": "已审批"},
                            ]
                        }
                    }
                ]
            }
        }
        result = parse(data_with_enum)
        assert len(result) > 0, "应解析成功"
        # 查找枚举属性
        found_enum = False
        for group in result:
            for attr in group.attributes:
                if attr.enums:
                    found_enum = True
                    assert len(attr.enums) == 2, "应有 2 个枚举项"
                    assert attr.enums[0].code == "0"
                    assert attr.enums[0].name == "待审批"
        assert found_enum, "应找到枚举属性"

    def test_quote_type_extraction(self):
        """测试参照类型提取"""
        result = parse(self.sample_data)
        found_quote = False
        for group in result:
            for attr in group.attributes:
                if attr.uri:
                    found_quote = True
                    assert attr.uri.startswith("/"), "URI 应以 / 开头"
        assert found_quote, "应找到参照类型的属性"

    def test_invalid_input_handling(self):
        """测试无效输入处理"""
        assert parse(None) == [], "None 输入应返回空列表"
        assert parse({}) == [], "空字典应返回空列表"
        assert parse([]) == [], "空列表应返回空列表"

    def test_missing_optional_fields(self):
        """测试缺失可选字段"""
        minimal_data = {
            "data": {
                "tableName": "minimal_table",
                "displayName": "最小表",
                "attributes": [],
                "keyAttribute": {"name": "id", "columnName": "id", "tableName": "minimal_table"}
            }
        }
        result = parse(minimal_data)
        assert len(result) > 0, "应能解析最小数据"


class TestAttributeInfo:
    """AttributeInfo 数据类测试"""

    def test_attribute_info_creation(self):
        """测试 AttributeInfo 创建"""
        attr = AttributeInfo(
            display_name="单据编号",
            db_column_name="billno",
            type="String",
            name="billno",
        )
        assert attr.display_name == "单据编号"
        assert attr.db_column_name == "billno"
        assert attr.type == "String"
        assert attr.uri is None
        assert attr.enums is None

    def test_attribute_info_with_uri(self):
        """测试带 URI 的 AttributeInfo"""
        attr = AttributeInfo(
            display_name="销售组织",
            db_column_name="pk_org",
            type="参照类型，此处为参照对象id，long类型，需使用toString()",
            name="pk_org",
            uri="/yonyou/bip/org/adminOrg",
        )
        assert attr.uri == "/yonyou/bip/org/adminOrg"

    def test_attribute_info_with_enums(self):
        """测试带枚举的 AttributeInfo"""
        attr = AttributeInfo(
            display_name="状态",
            db_column_name="status",
            type="enum",
            name="status",
            enums=[
                EnumItem(code="0", name="待审批"),
                EnumItem(code="1", name="已审批"),
            ]
        )
        assert attr.enums is not None
        assert len(attr.enums) == 2


class TestBizTableGroup:
    """BizTableGroup 数据类测试"""

    def test_biz_table_group_creation(self):
        """测试 BizTableGroup 创建"""
        group = BizTableGroup(
            bill_name="销售订单",
            domain="c-so",
            table_name="so_saleorder_h",
            attributes=[
                AttributeInfo(display_name="单据编号", db_column_name="billno", type="String", name="billno")
            ]
        )
        assert group.bill_name == "销售订单"
        assert group.domain == "c-so"
        assert group.table_name == "so_saleorder_h"
        assert len(group.attributes) == 1

    def test_biz_table_group_empty_attributes(self):
        """测试无属性的 BizTableGroup"""
        group = BizTableGroup(
            bill_name="测试单据",
            table_name="test_table"
        )
        assert group.attributes == []


def run_tests():
    """运行所有测试"""
    import traceback

    test_classes = [
        TestMetadataParse,
        TestAttributeInfo,
        TestBizTableGroup,
    ]

    passed = 0
    failed = 0

    for test_class in test_classes:
        print(f"\n{'='*60}")
        print(f"测试类: {test_class.__name__}")
        print("="*60)

        instance = test_class()
        if hasattr(instance, "setup_class"):
            try:
                instance.setup_class()
            except Exception as e:
                print(f"  [ERROR] setup_class 失败: {e}")
                traceback.print_exc()
                continue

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
