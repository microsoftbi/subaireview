"""审批引擎：逐条把提示词与送审材料交给大模型，写入结果并更新进度。"""
import json
import re

from . import db
from . import llm
from . import rules as R
from .parsers import EXPECTED

STAGES = ["解析文档结构", "抽取章节与字段", "规则比对中", "生成审批报告"]


def build_context(doc_id: int) -> dict:
    rows = db.query("SELECT * FROM sections WHERE doc_id=? ORDER BY id", (doc_id,))
    sections = {r["no"]: r["content"] for r in rows if r["no"]}
    full_text = "\n".join(r["content"] for r in rows)
    return {
        "doc_id": doc_id,
        "sections": sections,
        "full_text": full_text,
        "rows": rows,
    }


def _outline(ctx: dict) -> str:
    """章节清单：章节号、标题、字数与开头预览，供模型判断缺章与空章节。"""
    by_no = {r["no"]: r for r in ctx["rows"] if r["no"]}
    lines = []
    for no, title in EXPECTED:
        row = by_no.get(no)
        if not row:
            continue
        content = (row["content"] or "").strip()
        preview = re.sub(r"\s+", " ", content)[:80]
        lines.append(f"{no} {title}：{len(content)} 字；开头：{preview}")
    for no, row in by_no.items():
        if no not in {n for n, _ in EXPECTED}:
            content = (row["content"] or "").strip()
            preview = re.sub(r"\s+", " ", content)[:80]
            lines.append(f"{no} {row['title'] or '未命名章节'}：{len(content)} 字；开头：{preview}")
    return "【已识别章节清单】\n" + ("\n".join(lines) if lines else "（未识别到任何章节）")


def build_material(rule: dict, ctx: dict) -> str:
    """按规则声明的材料形态组装送审文本。"""
    mode = rule.get("material", "sections")
    if mode == "full":
        return "【申报文档全文】\n" + ctx["full_text"]
    if mode == "outline":
        return _outline(ctx)
    parts = []
    for no in rule.get("sections") or []:
        body = (ctx["sections"].get(no) or "").strip()
        if body:
            parts.append(f"【第 {no} 章】\n{body}")
        else:
            parts.append(f"【第 {no} 章】\n（该章节缺失或内容为空）")
    return "\n\n".join(parts)


def run_review(doc_id: int):
    db.execute("UPDATE documents SET status='running', progress=4, stage=?, error=NULL WHERE id=?",
               (STAGES[0], doc_id))
    db.execute("DELETE FROM rule_results WHERE doc_id=?", (doc_id,))
    run_cur = db.execute(
        "INSERT INTO review_runs(doc_id,status,started_at) VALUES(?,?,datetime('now','localtime'))",
        (doc_id, "running"))
    run_id = run_cur.lastrowid

    db.execute("UPDATE documents SET progress=22, stage=? WHERE id=?", (STAGES[1], doc_id))

    ctx = build_context(doc_id)
    rule_list = R.load_rules()
    total = len(rule_list)

    for i, rule in enumerate(rule_list, start=1):
        base = 30 + int(60 * i / total)
        db.execute("UPDATE documents SET progress=?, stage=? WHERE id=?",
                   (base, f"{STAGES[2]} {i}/{total}", doc_id))

        material = build_material(rule, ctx)
        trace = {}
        result = llm.judge(rule["prompt"], material, trace=trace)

        if not result:
            result = dict(
                verdict="warn",
                evidence="",
                section_no=rule.get("section_no", ""),
                message="未配置大模型或模型调用失败，本条规则无法自动判定，需人工复核。",
                suggestion="配置 LLM_API_KEY 后重新审批，或由人工完成本条审查。",
                confidence=0,
                need_human=1,
            )

        db.execute(
            """INSERT INTO llm_logs
               (doc_id, run_id, rule_id, rule_name, model, system_prompt, rule_prompt,
                material, raw_output, parsed_output, status, error, duration_ms)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (doc_id, run_id, rule["rule_id"], rule["name"], trace.get("model", ""),
             trace.get("system_prompt", ""), trace.get("rule_prompt", rule["prompt"]),
             trace.get("material", material), trace.get("raw_output", ""),
             json.dumps(result, ensure_ascii=False), trace.get("status", "failed"),
             trace.get("error", ""), trace.get("duration_ms", 0)),
        )

        db.execute(
            """INSERT INTO rule_results
               (doc_id, rule_id, name, category, kind, verdict, evidence,
                section_no, message, suggestion, confidence, need_human)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (doc_id, rule["rule_id"], rule["name"], rule["category"], rule["kind"],
             result.get("verdict", "warn"), (result.get("evidence") or "")[:300],
             result.get("section_no") or rule.get("section_no") or "",
             result.get("message", ""), result.get("suggestion", ""),
             result.get("confidence", 0.9), 1 if result.get("need_human") else 0),
        )

    summary = summarize(doc_id)
    db.execute(
        "UPDATE documents SET status='done', progress=100, stage=?, error=NULL WHERE id=?",
        (STAGES[3], doc_id),
    )
    db.execute(
        "UPDATE review_runs SET status='done', finished_at=datetime('now','localtime'),"
        " model=?, summary=? WHERE doc_id=? AND status='running'",
        ("llm" if llm.is_configured() else "none", json.dumps(summary, ensure_ascii=False), doc_id),
    )
    return summary


def summarize(doc_id: int) -> dict:
    rows = db.query("SELECT verdict, COUNT(*) c FROM rule_results WHERE doc_id=? GROUP BY verdict",
                    (doc_id,))
    counts = {r["verdict"]: r["c"] for r in rows}
    return {
        "total": sum(counts.values()),
        "pass": counts.get("pass", 0),
        "fail": counts.get("fail", 0),
        "warn": counts.get("warn", 0),
        "na": counts.get("na", 0),
    }


def fail_review(doc_id: int, message: str):
    db.execute("UPDATE documents SET status='failed', progress=0, error=? WHERE id=?",
               (message, doc_id))
    db.execute("UPDATE review_runs SET status='failed', finished_at=datetime('now','localtime')"
               " WHERE doc_id=? AND status='running'", (doc_id,))
