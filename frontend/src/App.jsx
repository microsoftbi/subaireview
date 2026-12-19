import React, { useCallback, useEffect, useRef, useState } from 'react'
import { api, fmtSize, VERDICT_LABEL } from './api.js'

const STATUS_LABEL = {
  pending: '待审批',
  parsing: '解析中',
  running: '审批中',
  done: '已审结',
  failed: '失败',
}

const MENUS = [
  { key: 'upload', label: '上传' },
  { key: 'docs', label: '申报管理' },
  { key: 'rules', label: '规则维护' },
]

export default function App() {
  const [docs, setDocs] = useState([])
  const [rules, setRules] = useState([])
  const [health, setHealth] = useState(null)
  const [dragging, setDragging] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [tab, setTabState] = useState(() => {
    const t = new URLSearchParams(window.location.search).get('tab')
    return MENUS.some((m) => m.key === t) ? t : 'docs'
  })
  const [audit, setAudit] = useState(null) // {document, run, logs}
  const fileRef = useRef(null)
  const pollRef = useRef(null)

  const refresh = useCallback(async () => {
    const list = await api.listDocuments()
    setDocs(list)
    return list
  }, [])

  const setTab = (key) => {
    setTabState(key)
    const url = new URL(window.location.href)
    if (key === 'docs') url.searchParams.delete('tab')
    else url.searchParams.set('tab', key)
    window.history.replaceState({}, '', url)
  }

  useEffect(() => {
    api.health().then(setHealth).catch(() => setHealth({ ok: false }))
    api.rules().then(setRules).catch(() => {})
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  // 直接打开审计链接：?doc=3&view=logs
  useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const docId = params.get('doc')
    if (params.get('view') === 'logs' && docId) {
      api.getLogs(docId).then(setAudit).catch((e) => setError(e.message))
    }
  }, [])

  // 审批中自动轮询
  useEffect(() => {
    if (pollRef.current) clearInterval(pollRef.current)
    pollRef.current = setInterval(() => {
      if (docs.some((d) => d.status === 'running')) {
        refresh().catch(() => {})
      }
    }, 1500)
    return () => clearInterval(pollRef.current)
  }, [docs, refresh])

  const handleFiles = async (files) => {
    setError('')
    const ok = []
    for (const file of files) {
      setBusy(true)
      try {
        await api.upload(file)
        ok.push(file.name)
      } catch (e) {
        setError(`${file.name}：${e.message}`)
      }
    }
    setBusy(false)
    await refresh()
    if (ok.length) {
      setNotice(ok.length === 1 ? `「${ok[0]}」上传成功` : `已成功上传 ${ok.length} 份文档`)
    }
  }

  const startReview = async (doc) => {
    setError('')
    try {
      await api.startReview(doc.id)
      await refresh()
    } catch (e) {
      setError(e.message)
    }
  }

  const openAudit = async (doc) => {
    setError('')
    try {
      const data = await api.getLogs(doc.id)
      setAudit(data)
      const url = new URL(window.location.href)
      url.searchParams.set('doc', doc.id)
      url.searchParams.set('view', 'logs')
      window.history.pushState({}, '', url)
    } catch (e) {
      setError(e.message)
    }
  }

  const closeAudit = () => {
    setAudit(null)
    const url = new URL(window.location.href)
    url.searchParams.delete('doc')
    url.searchParams.delete('view')
    window.history.pushState({}, '', url.pathname + url.search)
  }

  const refreshAudit = async () => {
    if (!audit?.document?.id) return
    try {
      setAudit(await api.getLogs(audit.document.id))
    } catch (e) {
      setError(e.message)
    }
  }

  const removeDoc = async (doc) => {
    if (!window.confirm(`确认删除「${doc.filename}」？`)) return
    await api.deleteDocument(doc.id)
    if (audit?.document?.id === doc.id) closeAudit()
    await refresh()
  }

  const seed = async () => {
    setBusy(true)
    try {
      await api.seed()
      await refresh()
    } catch (e) {
      setError(e.message)
    }
    setBusy(false)
  }

  const filteredDocs = statusFilter === 'all'
    ? docs
    : docs.filter((d) => d.status === statusFilter)

  return (
    <div className="page">
      <header className="site-header">
        <div className="site-header-inner">
          <div className="brand">
            <div className="logo">审</div>
            <div>
              <h1>游戏申报智能审批系统</h1>
              <p className="sub">规则 v1.1 · 提示词审查 · 输入输出可审计</p>
            </div>
          </div>
          <div className="meta">
            <span className={`pill ${health?.llm ? 'ok' : 'warn'}`}>
              {health?.llm ? '大模型已接入' : '大模型未配置 · 无法自动审查'}
            </span>
            <span className="pill">{rules.length} 条规则已加载</span>
          </div>
        </div>
      </header>

      <nav className="site-menubar">
        <div className="site-menubar-inner">
          {MENUS.map((m) => (
            <button
              key={m.key}
              className={`menu-item ${tab === m.key ? 'active' : ''}`}
              onClick={() => setTab(m.key)}
            >
              {m.label}
            </button>
          ))}
          <a className="menu-item" href="/settings.html">模型配置</a>
        </div>
      </nav>

      <div className="app">
      {error && <div className="banner error">{error}</div>}

      {tab === 'upload' && (
        <section className="panel">
          <section
            className={`dropzone ${dragging ? 'drag' : ''}`}
            onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault()
              setDragging(false)
              if (e.dataTransfer.files?.length) handleFiles([...e.dataTransfer.files])
            }}
            onClick={() => fileRef.current?.click()}
          >
            <input
              ref={fileRef}
              type="file"
              accept=".docx,.pdf,.md,.txt,.markdown"
              multiple
              hidden
              onChange={(e) => {
                if (e.target.files?.length) handleFiles([...e.target.files])
                e.target.value = ''
              }}
            />
            <div className="dz-icon">⇪</div>
            <div className="dz-title">{busy ? '上传解析中…' : '点击或拖拽上传申报文档'}</div>
            <div className="dz-hint">支持 docx / pdf / md / txt，单个文件上传后自动解析章节</div>
          </section>
        </section>
      )}

      {tab === 'docs' && (
        <section className="panel list-wrap">
          <div className="list-head">
            <h2>申报管理</h2>
            <span className="count">
              {statusFilter === 'all' ? `${docs.length} 份` : `${filteredDocs.length} / ${docs.length} 份`}
            </span>
            <select
              className="filter-select"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="all">全部状态</option>
              {Object.entries(STATUS_LABEL).map(([key, label]) => (
                <option key={key} value={key}>{label}</option>
              ))}
            </select>
            <button className="btn" onClick={seed} disabled={busy}>载入示例</button>
          </div>

          {docs.length === 0 && (
            <div className="empty">暂无文档，先到「上传」页上传一份申报文档，或点击「载入示例」体验完整流程。</div>
          )}

          {docs.length > 0 && filteredDocs.length === 0 && (
            <div className="empty">当前筛选条件下暂无文档。</div>
          )}

          {filteredDocs.map((doc) => (
            <div className="doc-row" key={doc.id}>
              <div className="doc-icon">{doc.filename.split('.').pop()?.slice(0, 4)}</div>

              <div className="doc-main">
                <div className="doc-name">{doc.filename}</div>
                <div className="doc-meta">
                  {fmtSize(doc.size)} · {doc.created_at}
                </div>

                {doc.status === 'running' && (
                  <div className="progress">
                    <div className="bar"><span style={{ width: `${doc.progress}%` }} /></div>
                    <span className="stage">{doc.stage}（{doc.progress}%）</span>
                  </div>
                )}
                {doc.status === 'failed' && <div className="doc-error">{doc.error}</div>}

                {doc.status === 'done' && doc.summary && (
                  <div className="summary">
                    <span className="tag pass">符合 {doc.summary.pass}</span>
                    <span className="tag fail">不符合 {doc.summary.fail}</span>
                    <span className="tag warn">待复核 {doc.summary.warn}</span>
                    <span className="tag na">不适用 {doc.summary.na}</span>
                  </div>
                )}
              </div>

              <div className="doc-actions">
                <span className={`status ${doc.status}`}>{STATUS_LABEL[doc.status]}</span>

                {doc.status !== 'running' && (
                  <button className="btn primary" onClick={() => startReview(doc)}>
                    智能审批
                  </button>
                )}
                {doc.status === 'done' && (
                  <a className="btn" href={`/report.html?doc=${doc.id}`}>查看报告</a>
                )}
                {doc.status !== 'pending' && (
                  <button className="btn" onClick={() => openAudit(doc)}>审计日志</button>
                )}
                <button className="btn ghost" onClick={() => removeDoc(doc)}>删除</button>
              </div>
            </div>
          ))}
        </section>
      )}

      {tab === 'rules' && (
        <RuleManager
          rules={rules}
          onRefresh={async () => {
            const list = await api.rules()
            setRules(list)
            return list
          }}
        />
      )}

      {audit && (
        <AuditModal
          audit={audit}
          onClose={closeAudit}
          onRefresh={refreshAudit}
        />
      )}

      {notice && (
        <div className="modal msgbox-modal">
          <div className="msgbox">
            <div className="msgbox-title">上传成功</div>
            <div className="msgbox-text">{notice}</div>
            <div className="modal-actions msgbox-actions">
              <button className="btn primary" onClick={() => setNotice('')}>确定</button>
            </div>
          </div>
        </div>
      )}
      </div>
    </div>
  )
}

function materialLabel(rule) {
  if (rule.material === 'full') return '全文'
  if (rule.material === 'outline') return '章节清单'
  return rule.sections?.length ? `第 ${rule.sections.join('、')} 章正文` : '章节正文'
}

function RuleManager({ rules, onRefresh }) {
  const [activeId, setActiveId] = useState(rules[0]?.rule_id || null)
  const [text, setText] = useState(rules[0]?.prompt || '')
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  useEffect(() => {
    if (!activeId && rules.length) {
      setActiveId(rules[0].rule_id)
      setText(rules[0].prompt || '')
    }
  }, [rules, activeId])

  const active = rules.find((r) => r.rule_id === activeId)
  const dirty = !!active && text !== active.prompt

  const pick = (id) => {
    if (id === activeId) return
    if (dirty && !window.confirm('当前提示词有未保存的修改，确认切换？')) return
    const next = rules.find((r) => r.rule_id === id)
    setActiveId(id)
    setText(next?.prompt || '')
    setMsg('')
    setErr('')
  }

  const save = async () => {
    if (!active) return
    if (!text.trim()) {
      setErr('提示词不能为空')
      return
    }
    setSaving(true)
    setErr('')
    setMsg('')
    try {
      const updated = await api.updateRule(active.rule_id, text.trim())
      await onRefresh()
      setText(updated.prompt)
      setMsg('已保存，后续审批将使用新提示词')
    } catch (e) {
      setErr(e.message)
    }
    setSaving(false)
  }

  const reset = async () => {
    if (!active) return
    if (!window.confirm(`确认将「${active.name}」的提示词恢复为默认？`)) return
    setSaving(true)
    setErr('')
    setMsg('')
    try {
      const updated = await api.resetRule(active.rule_id)
      await onRefresh()
      setText(updated.prompt)
      setMsg('已恢复默认提示词')
    } catch (e) {
      setErr(e.message)
    }
    setSaving(false)
  }

  return (
    <section className="panel rules-page">
      <div className="panel-head">
        <div>
          <h2>规则提示词维护</h2>
          <p className="sub">提示词保存在 SQLite 中，保存后立即用于后续审批</p>
        </div>
      </div>

      <div className="rules-grid">
        <div className="rule-pane">
          {rules.map((r) => (
            <button
              key={r.rule_id}
              className={`rule-item ${activeId === r.rule_id ? 'active' : ''}`}
              onClick={() => pick(r.rule_id)}
            >
              <span className="rid">{r.rule_id}</span>
              <span className="rname">{r.name}</span>
              <span className="rmeta">{r.category}</span>
            </button>
          ))}
        </div>

        <div className="detail-pane">
          {active ? (
            <>
              <div className="ar-head">
                <b>{active.rule_id} · {active.name}</b>
              </div>
              <div className="ar-meta">
                分类：{active.category} · 送审材料：{materialLabel(active)}
                {active.updated_at ? ` · 更新时间：${active.updated_at}` : ''}
              </div>
              <textarea
                className="prompt-editor"
                value={text}
                spellCheck={false}
                onChange={(e) => { setText(e.target.value); setMsg(''); setErr('') }}
              />
              <div className="editor-foot">
                <span className={`editor-msg ${err ? 'err' : ''}`}>{err || msg}</span>
                <div className="modal-actions">
                  <button className="btn" onClick={reset} disabled={saving}>恢复默认</button>
                  <button className="btn primary" onClick={save} disabled={saving || !dirty || !text.trim()}>
                    {saving ? '保存中…' : '保存'}
                  </button>
                </div>
              </div>
            </>
          ) : (
            <div className="hint">请选择左侧规则</div>
          )}
        </div>
      </div>
    </section>
  )
}

const LOG_STATUS_LABEL = {
  success: '调用成功',
  failed: '调用失败',
  unconfigured: '未配置大模型',
}

function parseOutput(text) {
  try {
    return JSON.parse(text || '{}')
  } catch {
    return {}
  }
}

function prettyOutput(text) {
  try {
    return JSON.stringify(JSON.parse(text || '{}'), null, 2)
  } catch {
    return text || ''
  }
}

function AuditModal({ audit, onClose, onRefresh }) {
  const { document: doc, run, logs } = audit
  const [copied, setCopied] = useState(false)
  const auditUrl = `${window.location.origin}/?doc=${doc.id}&view=logs`

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(auditUrl)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      window.prompt('复制审计链接', auditUrl)
    }
  }

  return (
    <div className="modal">
      <div className="modal-body audit-body">
        <div className="modal-head">
          <div>
            <h2>审批审计日志 · {doc.filename}</h2>
            <p className="sub">
              {run
                ? `运行 #${run.id} · ${run.model === 'llm' ? '大模型' : '未配置大模型'} · 开始 ${run.started_at || '-'} · 结束 ${run.finished_at || '进行中'}`
                : '尚无审批运行记录'}
            </p>
          </div>
          <div className="modal-actions">
            <button className="btn" onClick={onRefresh}>刷新</button>
            <button className="btn ghost" onClick={onClose}>关闭</button>
          </div>
        </div>

        <div className="audit-link">
          <span className="k">审计链接</span>
          <input readOnly value={auditUrl} onFocus={(e) => e.target.select()} />
          <button className="btn" onClick={copyLink}>{copied ? '已复制' : '复制链接'}</button>
        </div>

        {logs.length === 0 && (
          <div className="hint">
            {run
              ? '本次审批暂无日志（旧版本审批未记录输入输出），请重新审批后查看。'
              : '该文档尚未发起审批。'}
          </div>
        )}

        {logs.map((log) => (
          <LogCard key={log.id} log={log} />
        ))}
      </div>
    </div>
  )
}

function LogCard({ log }) {
  const parsed = parseOutput(log.parsed_output)
  const verdict = parsed.verdict
  return (
    <details className="log-card">
      <summary>
        <span className="rid">{log.rule_id}</span>
        <span className="log-name">{log.rule_name}</span>
        <span className={`log-status ${log.status}`}>{LOG_STATUS_LABEL[log.status] || log.status}</span>
        {verdict && <span className={`vtag ${verdict}`}>{VERDICT_LABEL[verdict] || verdict}</span>}
        <span className="log-duration">{log.duration_ms} ms</span>
        <span className="log-time">{log.created_at}</span>
      </summary>
      <div className="log-body">
        <div className="log-meta">模型：{log.model || '-'} · 规则：{log.rule_id}</div>
        {log.error && <div className="log-error">错误：{log.error}</div>}
        <LogBlock title="输入 · 规则提示词" text={log.rule_prompt} />
        <LogBlock title="输入 · 送审材料" text={log.material} />
        <LogBlock title="输入 · 系统提示词" text={log.system_prompt} />
        <LogBlock title="输出 · 模型原始返回" text={log.raw_output || '（无返回）'} />
        <LogBlock title="输出 · 解析后的结论" text={prettyOutput(log.parsed_output)} />
      </div>
    </details>
  )
}

function LogBlock({ title, text }) {
  return (
    <div className="log-block">
      <div className="k">{title}</div>
      <pre>{text || '（空）'}</pre>
    </div>
  )
}
