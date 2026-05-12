"""
快速元数据查找模块
使用预处理的metadata_lookup.json进行快速匹配，避免多次API调用
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from functools import lru_cache


@dataclass
class FastLookupResult:
    """快速查找结果"""
    found: bool = False
    uri: Optional[str] = None
    domain: Optional[str] = None
    table_name: Optional[str] = None
    schema: Optional[str] = None
    biz_name: Optional[str] = None
    metadata_name: Optional[str] = None
    match_type: Optional[str] = None  # 'exact_biz', 'exact_metadata', 'partial'


class MetadataFastLookup:
    """元数据快速查找器"""

    _instance: Optional["MetadataFastLookup"] = None
    _lookup_data: Optional[Dict[str, Any]] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def load_lookup_json(self, json_path: str) -> bool:
        """加载查找JSON文件"""
        try:
            p = Path(json_path)
            if not p.exists():
                return False
            with p.open("r", encoding="utf-8") as f:
                self._lookup_data = json.load(f)
            return True
        except Exception:
            return False

    def _normalize(self, s: str) -> str:
        """规范化字符串用于比较"""
        return s.strip().lower() if s else ""

    def _find_by_name(self, name: str, index: Dict[str, List[int]], records: List[Dict]) -> List[FastLookupResult]:
        """根据名称在索引中查找"""
        results = []
        norm_name = self._normalize(name)

        # 精确匹配
        if name in index:
            for idx in index[name]:
                rec = records[idx]
                results.append(FastLookupResult(
                    found=True,
                    uri=rec.get("uri"),
                    domain=rec.get("domain"),
                    table_name=rec.get("tableName"),
                    schema=rec.get("schema"),
                    biz_name=rec.get("bizName"),
                    metadata_name=rec.get("metadataName"),
                    match_type="exact"
                ))

        # 如果没有精确匹配，尝试模糊匹配
        if not results:
            for key in index.keys():
                norm_key = self._normalize(key)
                if norm_name and norm_key and norm_name in norm_key:
                    for idx in index[key]:
                        rec = records[idx]
                        results.append(FastLookupResult(
                            found=True,
                            uri=rec.get("uri"),
                            domain=rec.get("domain"),
                            table_name=rec.get("tableName"),
                            schema=rec.get("schema"),
                            biz_name=rec.get("bizName"),
                            metadata_name=rec.get("metadataName"),
                            match_type="partial"
                        ))
                        if len(results) >= 3:  # 限制模糊匹配结果数量
                            break
                if len(results) >= 3:
                    break

        return results

    def lookup(self, billname: str) -> List[FastLookupResult]:
        """
        根据单据名称查找元数据
        优先精确匹配bizName，然后匹配metadataName
        """
        if not self._lookup_data:
            return []

        records = self._lookup_data.get("records", [])
        biz_index = self._lookup_data.get("bizNameIndex", {})
        metadata_index = self._lookup_data.get("metadataNameIndex", {})

        if not records:
            return []

        # 先精确匹配bizName
        results = self._find_by_name(billname, biz_index, records)

        # 如果没有匹配，尝试metadataName
        if not results:
            results = self._find_by_name(billname, metadata_index, records)

        return results

    def lookup_multiple(self, billnames: List[str]) -> Dict[str, List[FastLookupResult]]:
        """批量查找多个单据名称"""
        return {name: self.lookup(name) for name in billnames}

    def get_by_uri(self, uri: str) -> Optional[FastLookupResult]:
        """根据URI直接查找"""
        if not self._lookup_data:
            return None

        uri_index = self._lookup_data.get("uriIndex", {})
        records = self._lookup_data.get("records", [])

        if uri in uri_index:
            idx = uri_index[uri]
            if idx < len(records):
                rec = records[idx]
                return FastLookupResult(
                    found=True,
                    uri=rec.get("uri"),
                    domain=rec.get("domain"),
                    table_name=rec.get("tableName"),
                    schema=rec.get("schema"),
                    biz_name=rec.get("bizName"),
                    metadata_name=rec.get("metadataName"),
                    match_type="uri"
                )
        return None

    @property
    def is_loaded(self) -> bool:
        return self._lookup_data is not None

    @property
    def total_records(self) -> int:
        return self._lookup_data.get("totalCount", 0) if self._lookup_data else 0


def get_fast_lookup(cfg: dict = None) -> MetadataFastLookup:
    """获取快速查找器实例"""
    lookup = MetadataFastLookup()

    if lookup.is_loaded:
        return lookup

    # 尝试从配置或默认路径加载
    if cfg:
        paths = cfg.get("paths") or {}
        json_path = paths.get("metadata_lookup_json")
        if json_path:
            if lookup.load_lookup_json(json_path):
                return lookup

    # 默认路径
    default_paths = [
        Path(__file__).parent.parent / "reference" / "metadata_lookup.json",
        Path(__file__).parent.parent.parent / "reference" / "metadata_lookup.json",
    ]

    for p in default_paths:
        if lookup.load_lookup_json(str(p)):
            return lookup

    return lookup
