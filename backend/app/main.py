"""游戏申报智能审批系统 · 后端服务

启动：uvicorn app.main:app --reload --port 8000
"""
import shutil
import time
from pathlib import Path
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db
from . import engine
from . import llm
from . import parsers
from . import rules as R

BASE_DIR = Path(__file__).resolve().parent.parent
UPLOAD_DIR = BASE_DIR / "data" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
DIST_DIR = BASE_DIR.parent / "frontend" / "dist"
SEED_DIR = BASE_DIR / "seed"

app = FastAPI(title="游戏申报智能审批系统", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# ------------------------------------------------------------------ 基础
@app.get("/api/health")
def health():
    return {"ok": True, "llm": llm.is_configured()}


# ------------------------------------------------------------------ 大模型配置
class SettingsIn(BaseModel):
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    model: Optional[str] = None


def _settings_payload():
    cfg = llm.get_llm_config()
    return {
        "llm": {
            "configured": bool(cfg["api_key"]),
            "api_key_masked": llm.mask_key(cfg["api_key"]),
            "base_url": cfg["base_url"],
            "model": cfg["model"],
        }
    }


@app.get("/api/settings")
def get_settings():
    return _settings_payload()


@app.put("/api/settings")
def update_settings(body: SettingsIn):
    if body.api_key is not None:
        llm.set_setting("llm_api_key", body.api_key.strip())
    if body.base_url is not None:
        base = body.base_url.strip().rstrip("/")
        if not (base.startswith("http://") or base.startswith("https://")):
            raise HTTPException(400, "接口地址需以 http:// 或 https:// 开头")
        llm.set_setting("llm_base_url", base)
    if body.model is not None:
        model = body.model.strip()
        if not model:
            raise HTTPException(400, "模型名称不能为空")
        llm.set_setting("llm_model", model)
    return _settings_payload()


class RulePromptIn(BaseModel):
    prompt: str


@app.get("/api/rules")
def list_rules():
    return R.load_rules()


@app.put("/api/rules/{rule_id}")
def update_rule_prompt(rule_id: str, body: RulePromptIn):
    prompt = body.prompt.strip()
    if not prompt:
        raise HTTPException(400, "提示词不能为空")
    rule = R.update_prompt(rule_id, prompt)
    if not rule:
        raise HTTPException(404, "规则不存在")
    return rule


@app.post("/api/rules/{rule_id}/reset")
def reset_rule_prompt(rule_id: str):
    rule = R.reset_prompt(rule_id)
    if not rule:
        raise HTTPException(404, "规则不存在")
    return rule


# ------------------------------------------------------------------ 文档
@app.post("/api/documents")
def upload_document(file: UploadFile = File(...)):
    suffix = Path(file.filename).suffix.lower()
    if suffix not in {".docx", ".pdf", ".md", ".txt", ".markdown"}:
        raise HTTPException(400, "仅支持 docx / pdf / md / txt")

    safe_name = f"{int(time.time() * 1000)}_{Path(file.filename).name}"
    path = UPLOAD_DIR / safe_name
    with path.open("wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        sections = parsers.parse_file(str(path), file.filename)
    except Exception as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(400, f"文档解析失败：{exc}") from exc

    cur = db.execute(
        "INSERT INTO documents(filename, stored_path, size) VALUES(?,?,?)",
        (file.filename, str(path), path.stat().st_size),
    )
    doc_id = cur.lastrowid
    for sec in sections:
        db.execute(
            "INSERT INTO sections(doc_id,no,title,content,anchor,char_start) VALUES(?,?,?,?,?,?)",
            (doc_id, sec["no"], sec["title"], sec["content"], sec["anchor"], sec["char_start"]),
        )
    return {"id": doc_id, "filename": file.filename, "sections": len(sections)}


@app.get("/api/documents")
def list_documents():
    rows = db.query(
        "SELECT id, filename, size, status, progress, stage, error, created_at "
        "FROM documents ORDER BY id DESC"
    )
    out = []
    for r in rows:
        summary = engine.summarize(r["id"]) if r["status"] == "done" else None
        out.append({**dict(r), "summary": summary})
    return out


@app.get("/api/documents/{doc_id}")
def get_document(doc_id: int):
    row = db.one("SELECT * FROM documents WHERE id=?", (doc_id,))
    if not row:
        raise HTTPException(404, "文档不存在")
    return {**dict(row), "summary": engine.summarize(doc_id) if row["status"] == "done" else None}


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int):
    row = db.one("SELECT stored_path FROM documents WHERE id=?", (doc_id,))
    if not row:
        raise HTTPException(404, "文档不存在")
    Path(row["stored_path"]).unlink(missing_ok=True)
    db.execute("DELETE FROM documents WHERE id=?", (doc_id,))
    db.execute("DELETE FROM sections WHERE doc_id=?", (doc_id,))
    db.execute("DELETE FROM rule_results WHERE doc_id=?", (doc_id,))
    db.execute("DELETE FROM review_runs WHERE doc_id=?", (doc_id,))
    db.execute("DELETE FROM llm_logs WHERE doc_id=?", (doc_id,))
    return {"ok": True}


@app.post("/api/documents/{doc_id}/review")
def start_review(doc_id: int, background: BackgroundTasks):
    row = db.one("SELECT id, status FROM documents WHERE id=?", (doc_id,))
    if not row:
        raise HTTPException(404, "文档不存在")
    if row["status"] == "running":
        raise HTTPException(409, "该文档正在审批中")

    background.add_task(_safe_review, doc_id)
    return {"accepted": True, "doc_id": doc_id}


def _safe_review(doc_id: int):
    try:
        engine.run_review(doc_id)
    except Exception as exc:
        engine.fail_review(doc_id, str(exc))


@app.get("/api/documents/{doc_id}/report")
def get_report(doc_id: int):
    doc = db.one("SELECT * FROM documents WHERE id=?", (doc_id,))
    if not doc:
        raise HTTPException(404, "文档不存在")
    results = db.query("SELECT * FROM rule_results WHERE doc_id=? ORDER BY id", (doc_id,))
    run = db.one("SELECT * FROM review_runs WHERE doc_id=? ORDER BY id DESC LIMIT 1", (doc_id,))
    return {
        "document": dict(doc),
        "summary": engine.summarize(doc_id),
        "rules": [dict(r) for r in results],
        "run": dict(run) if run else None,
    }


@app.get("/api/documents/{doc_id}/logs")
def get_review_logs(doc_id: int):
    """审计日志：返回最近一次审批中每条规则的输入（提示词/送审材料）与模型输出。"""
    doc = db.one("SELECT * FROM documents WHERE id=?", (doc_id,))
    if not doc:
        raise HTTPException(404, "文档不存在")
    run = db.one("SELECT * FROM review_runs WHERE doc_id=? ORDER BY id DESC LIMIT 1", (doc_id,))
    logs = []
    if run:
        logs = [dict(r) for r in db.query(
            "SELECT * FROM llm_logs WHERE doc_id=? AND run_id=? ORDER BY id", (doc_id, run["id"]))]
    return {
        "document": dict(doc),
        "run": dict(run) if run else None,
        "logs": logs,
    }


@app.get("/api/documents/{doc_id}/sections")
def get_sections(doc_id: int):
    rows = db.query("SELECT no,title,content,anchor,char_start FROM sections WHERE doc_id=? ORDER BY id",
                    (doc_id,))
    if not rows:
        raise HTTPException(404, "文档不存在或尚未解析")
    return [dict(r) for r in rows]


# ------------------------------------------------------------------ 示例文档
@app.post("/api/seed")
def seed_samples():
    count = 0
    for path in sorted(SEED_DIR.glob("*")):
        if path.suffix.lower() not in {".md", ".txt", ".docx"}:
            continue
        sections = parsers.parse_file(str(path), path.name)
        cur = db.execute(
            "INSERT INTO documents(filename, stored_path, size) VALUES(?,?,?)",
            (path.name, str(path), path.stat().st_size),
        )
        doc_id = cur.lastrowid
        for sec in sections:
            db.execute(
                "INSERT INTO sections(doc_id,no,title,content,anchor,char_start) VALUES(?,?,?,?,?,?)",
                (doc_id, sec["no"], sec["title"], sec["content"], sec["anchor"], sec["char_start"]),
            )
        count += 1
    return {"seeded": count}


# ------------------------------------------------------------------ 前端静态资源
if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(DIST_DIR), html=True), name="web")
else:
    @app.get("/")
    def no_frontend():
        return {"message": "前端尚未构建，请先执行 cd frontend && npm install && npm run build"}
