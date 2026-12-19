import React, { useEffect, useState } from 'react'
import { api } from './api.js'

export default function Settings() {
  const [cfg, setCfg] = useState(null)
  const [apiKey, setApiKey] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [model, setModel] = useState('')
  const [saving, setSaving] = useState(false)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')

  const apply = (llm) => {
    setCfg(llm)
    setBaseUrl(llm.base_url)
    setModel(llm.model)
  }

  useEffect(() => {
    api.getSettings()
      .then((data) => apply(data.llm))
      .catch((e) => setErr(e.message))
  }, [])

  const save = async (clearKey = false) => {
    setSaving(true)
    setMsg('')
    setErr('')
    const payload = { base_url: baseUrl, model }
    if (clearKey) payload.api_key = ''
    else if (apiKey.trim()) payload.api_key = apiKey.trim()
    try {
      const data = await api.updateSettings(payload)
      apply(data.llm)
      setApiKey('')
      setMsg(clearKey ? '已清除 API Key' : '配置已保存，后续审批立即生效')
    } catch (e) {
      setErr(e.message)
    }
    setSaving(false)
  }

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
            <span className={`pill ${cfg?.configured ? 'ok' : 'warn'}`}>
              {cfg?.configured ? '大模型已配置' : '大模型未配置'}
            </span>
          </div>
        </div>
      </header>

      <nav className="site-menubar">
        <div className="site-menubar-inner">
          <a className="menu-item" href="/?tab=upload">上传</a>
          <a className="menu-item" href="/">申报管理</a>
          <a className="menu-item" href="/?tab=rules">规则维护</a>
          <a className="menu-item active" href="/settings.html">模型配置</a>
        </div>
      </nav>

      <div className="app settings-page">
      {err && <div className="banner error">{err}</div>}

      <div className="panel-head">
        <div>
          <h2>大模型配置</h2>
          <p className="sub">配置 OpenAI 兼容接口 · 保存后立即生效，无需重启</p>
        </div>
      </div>

      <section className="settings-card">
        <div className="field">
          <label htmlFor="api-key">API Key</label>
          <input
            id="api-key"
            type="password"
            autoComplete="off"
            value={apiKey}
            placeholder={cfg?.api_key_masked ? `已配置：${cfg.api_key_masked}（留空保持不变）` : '请输入 API Key'}
            onChange={(e) => { setApiKey(e.target.value); setMsg(''); setErr('') }}
          />
          <div className="field-hint">Key 保存在本机 SQLite 中，页面不会回显完整 Key</div>
        </div>

        <div className="field">
          <label htmlFor="base-url">接口地址（Base URL）</label>
          <input
            id="base-url"
            value={baseUrl}
            placeholder="https://api.openai.com/v1"
            onChange={(e) => { setBaseUrl(e.target.value); setMsg(''); setErr('') }}
          />
          <div className="field-hint">OpenAI 兼容接口地址，默认 https://api.openai.com/v1</div>
        </div>

        <div className="field">
          <label htmlFor="model">模型名称</label>
          <input
            id="model"
            value={model}
            placeholder="gpt-4o-mini"
            onChange={(e) => { setModel(e.target.value); setMsg(''); setErr('') }}
          />
          <div className="field-hint">例如 gpt-4o-mini、deepseek-chat、qwen-plus 等</div>
        </div>

        <div className="settings-actions">
          <span className="editor-msg">{msg}</span>
          <div className="modal-actions">
            {cfg?.configured && (
              <button className="btn" onClick={() => save(true)} disabled={saving}>清除 Key</button>
            )}
            <button className="btn primary" onClick={() => save(false)} disabled={saving}>
              {saving ? '保存中…' : '保存配置'}
            </button>
          </div>
        </div>
      </section>
      </div>
    </div>
  )
}
