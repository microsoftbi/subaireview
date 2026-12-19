import React, { useEffect, useRef, useState } from 'react'
import { api, VERDICT_LABEL } from './api.js'

export default function ReportPage() {
  const docId = new URLSearchParams(window.location.search).get('doc')
  const [report, setReport] = useState(null)
  const [error, setError] = useState('')
  const [active, setActive] = useState(null)
  const [sections, setSections] = useState([])
  const [loadingSec, setLoadingSec] = useState(false)
  const [reRunning, setReRunning] = useState(false)
  const pollRef = useRef(null)

  const syncActive = (data) => {
    setActive((prev) => {
      if (!prev) return data.rules[0] || null
      return data.rules.find((r) => r.rule_id === prev.rule_id) || data.rules[0] || null
    })
  }

  const startPolling = () => {
    if (pollRef.current) clearInterval(pollRef.current)
    setReRunning(true)
    pollRef.current = setInterval(async () => {
      try {
        const data = await api.getReport(docId)
        setReport(data)
        syncActive(data)
        if (data.run?.status !== 'running') {
          clearInterval(pollRef.current)
          pollRef.current = null
          setReRunning(false)
        }
      } catch {
        // 轮询期间忽略瞬时错误
      }
    }, 1500)
  }

  useEffect(() => {
    if (!docId) {
      setError('缺少文档参数，请从文档列表进入。')
      return
    }
    api.getReport(docId)
      .then((data) => {
        setReport(data)
        syncActive(data)
        if (data.run?.status === 'running') startPolling()
      })
      .catch((e) => setError(e.message))

    setLoadingSec(true)
    api.getSections(docId)
      .then(setSections)
      .catch(() => setSections([]))
      .finally(() => setLoadingSec(false))

    return () => {
      if (pollRef.current) clearInterval(pollRef.current)
    }
  }, [docId])

  const reReview = async () => {
    setError('')
    try {
      await api.startReview(docId)
      startPolling()
    } catch (e) {
      setError(e.message)
    }
  }

  const jumpTo = (rule) => {
    setActive(rule)
    setTimeout(() => {
      document
        .getElementById(`sec-${rule.section_no || 'na'}`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }, 60)
  }

  if (!report) {
    return (
      <div className="report-page">
        <main className="report-main">
          <div className="modal-head">
            <div>
              <h2>审批报告</h2>
              <p className="sub">{error ? '加载失败' : '加载中…'}</p>
            </div>
            <div className="modal-actions">
              <a className="btn ghost" href="/">返回列表</a>
            </div>
          </div>
          {error && <div className="banner error">{error}</div>}
        </main>
      </div>
    )
  }

  const groups = report.rules.reduce((acc, r) => {
    ;(acc[r.category] ||= []).push(r)
    return acc
  }, {})

  return (
    <div className="report-page">
      <aside className="report-side">
        <div className="side-head">
          <a className="btn ghost" href="/">← 返回列表</a>
          <div className="side-title">审查条目</div>
          <div className="side-sub">{report.document.filename}</div>
        </div>
        <div className="rule-pane">
          {report.rules.length === 0 && <div className="hint">暂无审查结果</div>}
          {Object.entries(groups).map(([cat, list]) => (
            <div className="group" key={cat}>
              <h3>{cat}</h3>
              {list.map((r) => (
                <button
                  key={r.rule_id}
                  className={`rule-item ${active?.rule_id === r.rule_id ? 'active' : ''}`}
                  onClick={() => jumpTo(r)}
                >
                  <span className={`dot ${r.verdict}`} />
                  <span className="rid">{r.rule_id}</span>
                  <span className="rname">{r.name}</span>
                  <span className={`vtag ${r.verdict}`}>{VERDICT_LABEL[r.verdict]}</span>
                </button>
              ))}
            </div>
          ))}
        </div>
      </aside>

      <main className="report-main">
        <div className="modal-head">
          <div>
            <h2>审批报告 · {report.document.filename}</h2>
            <p className="sub">
              {report.run?.model === 'llm' ? '审查方式：大模型提示词' : '未配置大模型，各规则均需人工复核'}
              {' · '}{report.run?.finished_at || ''}
            </p>
          </div>
          <div className="modal-actions">
            <a className="btn" href={`/?doc=${report.document.id}&view=logs`}>审计日志</a>
            <button className="btn" onClick={reReview} disabled={reRunning}>
              {reRunning ? '审批中…' : '重新审批'}
            </button>
          </div>
        </div>

        {error && <div className="banner error">{error}</div>}

        <div className="stat-row">
          <Stat label="规则总数" value={report.summary.total} />
          <Stat label="符合" value={report.summary.pass} cls="pass" />
          <Stat label="不符合" value={report.summary.fail} cls="fail" />
          <Stat label="需人工复核" value={report.summary.warn} cls="warn" />
        </div>

        <div className="detail-pane">
          {active ? (
            <ActiveRule rule={active} />
          ) : (
            <div className="hint">点击左侧任一规则，查看结论与原文定位。</div>
          )}
        </div>

        <div className="doc-pane">
          <h3>文档原文</h3>
          {loadingSec && <div className="hint">加载章节中…</div>}
          {!loadingSec && sections.length === 0 && <div className="hint">未解析到章节内容。</div>}
          {sections.map((sec) => (
            <div
              id={`sec-${sec.no || 'na'}`}
              key={sec.anchor || sec.no}
              className={`sec ${active?.section_no && sec.no === active.section_no ? 'hit' : ''}`}
            >
              <div className="sec-title">
                {sec.no ? `[${sec.no}] ` : ''}{sec.title}
              </div>
              <pre>{sec.content}</pre>
            </div>
          ))}
        </div>
      </main>
    </div>
  )
}

function Stat({ label, value, cls }) {
  return (
    <div className={`stat ${cls || ''}`}>
      <div className="v">{value}</div>
      <div className="l">{label}</div>
    </div>
  )
}

function ActiveRule({ rule }) {
  return (
    <div className="active-rule">
      <div className="ar-head">
        <span className={`dot ${rule.verdict}`} />
        <b>{rule.rule_id} · {rule.name}</b>
        <span className={`vtag ${rule.verdict}`}>{VERDICT_LABEL[rule.verdict]}</span>
      </div>
      <div className="ar-meta">
        分类：{rule.category} · 判定方式：大模型提示词
        {rule.section_no ? ` · 定位：第 ${rule.section_no} 章` : ''}
      </div>
      <div className="ar-block">
        <div className="k">结论</div>
        <div>{rule.message}</div>
      </div>
      {rule.evidence && (
        <div className="ar-block">
          <div className="k">原文证据</div>
          <blockquote>{rule.evidence}</blockquote>
        </div>
      )}
      {rule.suggestion && (
        <div className="ar-block">
          <div className="k">整改建议</div>
          <div>{rule.suggestion}</div>
        </div>
      )}
      {rule.need_human === 1 && (
        <div className="ar-warn">此条结论需人工复核，不能直接作为审批依据。</div>
      )}
    </div>
  )
}
