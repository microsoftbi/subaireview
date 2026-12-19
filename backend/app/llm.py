"""大模型调用：OpenAI 兼容接口，返回统一结构的审查结论。

配置优先级：SQLite settings 表（前端「模型配置」页保存） > 环境变量 > 默认值。
环境变量：LLM_API_KEY、LLM_BASE_URL、LLM_MODEL
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request

from . import db

DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MODEL = "gpt-4o-mini"

SYSTEM_PROMPT = (
    "你是游戏出版申报材料的内容审查员，只能依据用户提供的申报材料作判断。\n"
    "硬性约束：\n"
    "1. 只能使用提供的材料，不得使用你自己的游戏知识补充事实。\n"
    "2. 每条结论必须附逐字摘录的原文证据，摘录必须与原文完全一致，不得改写、补全或修正错别字；"
    "找不到证据时 evidence 留空。\n"
    "3. 材料不足以判断时输出 warn（需人工复核）并说明缺少什么信息，不得因「看起来没问题」而判 pass。\n"
    "4. 每条规则独立判断，不要因为其他规则通过而放宽本条。\n"
    "5. 只输出合法 JSON，不加任何解释性文字，不加 markdown 代码块标记。"
)

VERDICT_MAP = {
    "pass": "pass", "fail": "fail", "warn": "warn", "na": "na",
    "符合": "pass", "通过": "pass",
    "不符合": "fail", "不通过": "fail",
    "需人工": "warn", "需人工复核": "warn", "待复核": "warn",
    "不适用": "na",
}

MAX_CHARS = 12000


def get_setting(key: str) -> str:
    row = db.one("SELECT value FROM settings WHERE key=?", (key,))
    return (row["value"] or "") if row else ""


def set_setting(key: str, value: str):
    db.execute(
        "INSERT INTO settings(key,value,updated_at) VALUES(?,?,datetime('now','localtime')) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=datetime('now','localtime')",
        (key, value),
    )


def get_llm_config() -> dict:
    api_key = get_setting("llm_api_key") or os.getenv("LLM_API_KEY", "")
    base_url = get_setting("llm_base_url") or os.getenv("LLM_BASE_URL", DEFAULT_BASE_URL)
    model = get_setting("llm_model") or os.getenv("LLM_MODEL", DEFAULT_MODEL)
    return {"api_key": api_key, "base_url": base_url.rstrip("/"), "model": model}


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return f"{key[:3]}****{key[-4:]}"


def is_configured() -> bool:
    return bool(get_llm_config()["api_key"])


def _parse_json(content: str) -> dict:
    content = content.strip()
    if content.startswith("```"):
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.S).strip()
    return json.loads(content)


def _to_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes", "是"}
    return bool(value)


def _normalize(data) -> dict | None:
    if not isinstance(data, dict):
        return None
    raw = str(data.get("verdict", "")).strip()
    verdict = VERDICT_MAP.get(raw) or VERDICT_MAP.get(raw.lower())
    if not verdict:
        verdict = "warn"

    evidence = data.get("evidence", "")
    if isinstance(evidence, list):
        evidence = "；".join(str(x) for x in evidence if x)
    elif evidence is None:
        evidence = ""

    try:
        confidence = float(data.get("confidence", 0.9))
    except (TypeError, ValueError):
        confidence = 0.9
    confidence = max(0.0, min(1.0, confidence))

    need_human = _to_bool(data.get("need_human") or data.get("needs_human")) or verdict == "warn"

    return {
        "verdict": verdict,
        "evidence": str(evidence),
        "section_no": str(data.get("section_no") or "").strip(),
        "message": str(data.get("message") or ""),
        "suggestion": str(data.get("suggestion") or ""),
        "confidence": confidence,
        "need_human": need_human,
    }


def judge(prompt: str, text: str, model: str | None = None, trace: dict | None = None) -> dict | None:
    """调用模型做单条规则判定，返回统一结构或 None（未配置/调用失败）。

    trace 传入 dict 时，回填本次调用的输入输出（模型、提示词、送审材料、原始返回、
    状态、错误、耗时），供引擎写入审计日志。
    """
    cfg = get_llm_config()
    model = model or cfg["model"]
    sent_text = text[:MAX_CHARS]
    if trace is None:
        trace = {}
    trace.update({
        "model": model,
        "system_prompt": SYSTEM_PROMPT,
        "rule_prompt": prompt,
        "material": sent_text,
        "raw_output": "",
        "status": "failed",
        "error": "",
        "duration_ms": 0,
    })

    if not cfg["api_key"]:
        trace["status"] = "unconfigured"
        trace["error"] = "未配置大模型 API Key"
        return None

    api_key = cfg["api_key"]
    base = cfg["base_url"]

    payload = {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"{prompt}\n\n【待审材料】\n{sent_text}"},
        ],
    }

    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        trace["raw_output"] = content
        result = _normalize(_parse_json(content))
        if result is None:
            raise ValueError("模型输出不是 JSON 对象")
        trace["status"] = "success"
        return result
    except Exception as exc:  # 网络或解析失败时由引擎转人工复核
        trace["status"] = "failed"
        trace["error"] = str(exc)
        print(f"[llm] 调用失败，本条规则转人工复核：{exc}")
        return None
    finally:
        trace["duration_ms"] = int((time.time() - started) * 1000)
