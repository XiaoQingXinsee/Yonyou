"""
开放平台 access_token 获取与缓存，对齐 Java：
- AccessTokenUtils.sendTokenRequest + SignHelper.sign
- GenericResponse.SUCCESS_CODE == "00000"
- AccessTokenResponse: access_token, expire（秒）

常见失败原因：将 token 接口的成功码误当成 200；开放平台约定为 "00000"（五个 0）。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import threading
import time
import urllib.parse
from typing import Any, Dict, Optional, Tuple

import requests

# 与 com.yonyou.entrance.tool.util.GenericResponse.SUCCESS_CODE 一致
TOKEN_SUCCESS_CODE = "00000"

# 全局限流器实例
_rate_limiter = None
_rate_limiter_lock = threading.Lock()


def _get_rate_limiter(cfg: dict):
    """获取或创建限流器实例"""
    global _rate_limiter
    rate_cfg = cfg.get("rate_limit") or {}
    if not rate_cfg.get("enabled", False):
        return None
    if _rate_limiter is None:
        with _rate_limiter_lock:
            if _rate_limiter is None:
                from retry_utils import RateLimiter
                rate = float(rate_cfg.get("requests_per_second", 10.0))
                capacity = float(rate_cfg.get("burst_capacity", 20.0))
                _rate_limiter = RateLimiter(rate=rate, capacity=capacity)
    return _rate_limiter


def _acquire_rate_limit(cfg: dict) -> None:
    """获取限流令牌"""
    limiter = _get_rate_limiter(cfg)
    if limiter:
        limiter.acquire()


def _request_get_java_style(
    url: str,
    param_map: Dict[str, str],
    *,
    verify: bool,
    timeout: int,
) -> requests.Response:
    """
    对齐 **RequestTool.doGet**（仅用于 getAccessToken）：用 key=value& 直接拼接，**不对值二次编码**。
    SignHelper.sign 已对 Base64 做 URLEncoder；若此处再用 requests(params=)，会把 `%` 编成 `%25`，
    服务端验签会得到「签名不正确」。

    元数据请求请用 HttpGetUtil.buildFullUrl 风格（对值 UTF-8 编码），见 http_get_json。
    """
    if not param_map:
        return requests.get(url, timeout=timeout, verify=verify)
    qs = "&".join(f"{k}={v}" for k, v in param_map.items())
    full = f"{url}?{qs}"
    return requests.get(full, timeout=timeout, verify=verify)

_lock = threading.Lock()
# key -> (token, expires_at_unix: float)
_cache: Dict[str, Tuple[str, float]] = {}


def _cache_key(api: dict) -> str:
    base = (api.get("base_url") or "").strip().rstrip("/")
    app_key = api.get("app_key") or ""
    return f"{base}|{app_key}"


def invalidate_token_cache(cfg: dict) -> None:
    """强制下次请求重新拉取 token（401 / 业务提示令牌失效时调用）。"""
    api = cfg.get("api") or {}
    with _lock:
        _cache.pop(_cache_key(api), None)


def clear_all_token_caches() -> None:
    with _lock:
        _cache.clear()


def _sign(params: Dict[str, str], suite_secret: str) -> str:
    tree = dict(sorted(params.items()))
    sb = "".join(f"{k}{v}" for k, v in tree.items())
    mac = hmac.new(
        suite_secret.encode("utf-8"),
        sb.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    b64 = base64.b64encode(mac).decode("ascii")
    return urllib.parse.quote(b64, safe="")


def _is_token_response_success(code: Optional[str]) -> bool:
    if code is None:
        return False
    c = str(code).strip()
    # 主路径：开放平台 GenericResponse
    if c == TOKEN_SUCCESS_CODE:
        return True
    # 少数环境兼容
    return c in ("000000", "200", "0")


def _parse_token_payload(data: dict, api: dict) -> Tuple[str, float]:
    """返回 (access_token, expires_at_unix)。"""
    inner = data.get("data")
    if not isinstance(inner, dict):
        inner = {}
    tok = inner.get("access_token") or inner.get("accessToken")
    if not tok:
        tok = data.get("access_token") or data.get("accessToken")
    if not tok:
        raise RuntimeError(f"Token 响应中无 access_token: {data}")

    skew = float(api.get("token_refresh_skew_seconds", 120))
    fallback_ttl = float(api.get("token_fallback_ttl_seconds", 3500))

    exp_raw = inner.get("expire")
    if exp_raw is None:
        exp_raw = inner.get("expires_in")
    now = time.time()
    expires_at: float
    if exp_raw is not None:
        try:
            exp_val = float(exp_raw)
        except (TypeError, ValueError):
            exp_val = fallback_ttl
        # 绝对时间戳（秒或毫秒）
        if exp_val > 1e12:
            expires_at = exp_val / 1000.0
        elif exp_val > 1e10:
            expires_at = exp_val
        else:
            # 相对有效期（秒），与 AccessTokenResponse.expire 注释一致
            expires_at = now + exp_val
    else:
        expires_at = now + fallback_ttl

    # 提前 skew 秒视为过期，避免边界请求失败
    expires_at = max(now, expires_at - skew)
    return str(tok), expires_at


def get_access_token(cfg: dict, *, force_refresh: bool = False) -> str:
    """
    获取 access_token（带进程内缓存与过期刷新）。
    与 BusinessObjectMetadataParser 中每次请求前调用 AccessTokenUtils.getAccessToken 语义一致，
    但通过缓存减少对 getAccessToken 的调用次数，并在过期前自动刷新。
    """
    api = cfg.get("api") or {}
    key = _cache_key(api)
    now = time.time()

    if not force_refresh:
        with _lock:
            ent = _cache.get(key)
            if ent is not None:
                token, expires_at = ent
                if now < expires_at:
                    return token

    app_key = str(api.get("app_key", "")).strip()
    app_secret = str(api.get("app_secret", "")).strip()
    if not app_key or not app_secret:
        raise RuntimeError("api.app_key / api.app_secret 不能为空，请检查 config.yaml")

    base = (api.get("base_url") or "").strip().rstrip("/")
    path = api.get("path_token", "/iuap-api-auth/open-auth/selfAppAuth/getAccessToken")
    url = f"{base}{path}"

    params = {
        "appKey": app_key,
        "timestamp": str(int(time.time() * 1000)),
    }
    params["signature"] = _sign(params, app_secret)

    verify = not bool(api.get("insecure_tls"))
    timeout = int(api.get("http_timeout_seconds", 120))

    r = _request_get_java_style(url, params, verify=verify, timeout=timeout)
    r.raise_for_status()
    # 使用 UTF-8 解码响应内容，避免中文乱码
    try:
        body = json.loads(r.content.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise RuntimeError(f"Token 接口返回非 JSON: {e}") from e
    if not isinstance(body, dict):
        raise RuntimeError("Token 接口返回非 JSON 对象")

    code = body.get("code")
    if not _is_token_response_success(
        str(code).strip() if code is not None else None
    ):
        msg = body.get("message") or body.get("msg") or ""
        raise RuntimeError(
            f"获取 access_token 失败: code={code!r}, message={msg!r}。"
            f" 若为开放平台，成功码应为 {TOKEN_SUCCESS_CODE!r}（见 GenericResponse）。"
        )

    token, expires_at = _parse_token_payload(body, api)
    with _lock:
        _cache[key] = (token, expires_at)
    return token


def _should_retry_with_new_token(
    cfg: dict, http_status: int, payload: Any
) -> bool:
    if http_status == 401:
        return True
    if not isinstance(payload, dict):
        return False
    api = cfg.get("api") or {}
    extra_codes = api.get("auth_retry_business_codes") or []
    code = str(payload.get("code") or "")
    if code in {str(x) for x in extra_codes}:
        return True
    msg = str(payload.get("message") or payload.get("msg") or "").lower()
    needles = (
        "令牌失效",
        "token失效",
        "token expired",
        "access_token无效",
        "无效token",
        "token已过期",
    )
    return any(n in msg for n in needles)


def http_get_json(
    cfg: dict,
    path: str,
    extra_params: Optional[Dict[str, str]] = None,
    *,
    _retry_after_auth: bool = True,
) -> Any:
    """
    携带 access_token 的 GET，与 BusinessObjectMetadataParser 中 queryMap + HttpGetUtil 一致：
    参数值需 UTF-8 编码（如中文单据名），对齐 HttpGetUtil.buildFullUrl。

    遇 401 或疑似令牌失效时清空缓存并重试一次。
    支持限流配置（rate_limit）。
    """
    # 应用限流
    _acquire_rate_limit(cfg)

    api = cfg.get("api") or {}
    base = (api.get("base_url") or "").strip().rstrip("/")
    url = f"{base}{path}"

    token = get_access_token(cfg)
    params: Dict[str, str] = {"access_token": token}
    if extra_params:
        params.update(extra_params)

    verify = not bool(api.get("insecure_tls"))
    timeout = int(api.get("http_timeout_seconds", 120))

    # 与 HttpGetUtil 一致：对参数值编码一次（requests 负责）；勿对 access_token 二次预编码
    r = requests.get(url, params=params, timeout=timeout, verify=verify)

    # 使用 UTF-8 解码响应内容，避免中文乱码
    try:
        payload = json.loads(r.content.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        payload = None

    if _retry_after_auth and _should_retry_with_new_token(
        cfg, r.status_code, payload
    ):
        invalidate_token_cache(cfg)
        get_access_token(cfg, force_refresh=True)
        return http_get_json(
            cfg, path, extra_params, _retry_after_auth=False
        )

    r.raise_for_status()
    if payload is not None:
        return payload
    try:
        return json.loads(r.content.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        snippet = (r.content.decode("utf-8", errors="replace") or "")[:800]
        raise RuntimeError(f"元数据接口返回非 JSON（前 800 字符）: {snippet}") from e
