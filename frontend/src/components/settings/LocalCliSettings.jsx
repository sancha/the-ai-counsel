import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../../api';
import { LOCAL_CLI_PROVIDERS } from '../../constants/localCliProviders';
import { useI18n } from '../../i18n';
import './LocalCliSettings.css';

export default function LocalCliSettings({
  onSettingsChange,
  onModelsRefresh,
}) {
  const { t } = useI18n();
  const [providers, setProviders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState({});
  const [testResults, setTestResults] = useState({});
  const [expanded, setExpanded] = useState({});
  const [drafts, setDrafts] = useState({});
  const [error, setError] = useState(null);

  const loadStatus = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getLocalCliStatus();
      const list = Array.isArray(data?.providers) ? data.providers : [];
      setProviders(list);
      const nextDrafts = {};
      list.forEach((p) => {
        nextDrafts[p.id] = {
          binary_path: p.configured_binary_path || '',
          custom_models_text: (p.custom_models || []).join(', '),
        };
      });
      setDrafts(nextDrafts);
    } catch (err) {
      setError(err.message || 'Failed to inspect local CLIs');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadStatus();
  }, [loadStatus]);

  const updateProvider = async (providerId, patch) => {
    setBusy((prev) => ({ ...prev, [providerId]: true }));
    setError(null);
    try {
      const res = await api.updateLocalCliConfig(providerId, patch);
      if (res?.provider) {
        setProviders((prev) =>
          prev.map((item) => (item.id === providerId ? res.provider : item))
        );
      }
      if (res?.settings) {
        onSettingsChange?.(res.settings);
      }
      await onModelsRefresh?.();
    } catch (err) {
      setError(err.message || 'Failed to save local CLI settings');
    } finally {
      setBusy((prev) => ({ ...prev, [providerId]: false }));
    }
  };

  const handleSaveAdvanced = async (providerId) => {
    const draft = drafts[providerId] || {};
    const customModels = String(draft.custom_models_text || '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean);
    await updateProvider(providerId, {
      binary_path: draft.binary_path || '',
      custom_models: customModels,
    });
  };

  const handleRunTest = async (providerId) => {
    setBusy((prev) => ({ ...prev, [`test:${providerId}`]: true }));
    setTestResults((prev) => ({ ...prev, [providerId]: null }));
    try {
      const res = await api.testLocalCli(providerId, { live: true });
      setTestResults((prev) => ({ ...prev, [providerId]: res }));
    } catch (err) {
      setTestResults((prev) => ({
        ...prev,
        [providerId]: { success: false, message: err.message || 'Test failed' },
      }));
    } finally {
      setBusy((prev) => ({ ...prev, [`test:${providerId}`]: false }));
    }
  };

  return (
    <div className="subsection local-cli-section" style={{ marginTop: '24px' }}>
      <div className="local-cli-header">
        <div>
          <h4>{t('Local Subscription CLIs (No API Keys)')}</h4>
          <p className="local-cli-subtitle">
            {t('Run your locally signed-in Claude Code, OpenAI Codex, and Antigravity (Gemini) CLIs directly inside the active project directory.')}
          </p>
        </div>
        <button
          type="button"
          className="reset-defaults-button"
          onClick={loadStatus}
          disabled={loading}
        >
          {loading ? t('Checking…') : t('Re-check CLIs')}
        </button>
      </div>

      {error && <div className="test-result error">{error}</div>}

      <div className="local-cli-grid">
        {LOCAL_CLI_PROVIDERS.map((meta) => {
          const info = providers.find((p) => p.id === meta.id);
          const installed = Boolean(info?.installed);
          const enabled = Boolean(info?.enabled);
          const readOnly = info?.read_only !== false;
          const ephemeral = Boolean(info?.ephemeral_sessions);
          const isBusy = Boolean(busy[meta.id]);
          const isTesting = Boolean(busy[`test:${meta.id}`]);
          const testRes = testResults[meta.id];
          const isExpanded = Boolean(expanded[meta.id]);
          const draft = drafts[meta.id] || { binary_path: '', custom_models_text: '' };

          return (
            <div key={meta.id} className={`local-cli-card ${enabled ? 'enabled' : ''}`}>
              <div className="local-cli-card__top">
                <div className="local-cli-card__identity">
                  <span className="local-cli-card__icon" style={{ borderColor: meta.color }}>
                    {meta.icon}
                  </span>
                  <div>
                    <div className="local-cli-card__title">
                      <span>{meta.label}</span>
                      <span className={`local-cli-badge ${installed ? 'ready' : 'missing'}`}>
                        {loading
                          ? t('Checking…')
                          : installed
                            ? t('Installed')
                            : t('Not found')}
                      </span>
                      {installed && info?.auth_detected && (
                        <span className="local-cli-badge auth">
                          {t('Login detected')}
                        </span>
                      )}
                    </div>
                    <p className="local-cli-card__desc">{t(meta.description)}</p>
                  </div>
                </div>

                <label className="toggle-switch" title={t('Enable in model pickers')}>
                  <input
                    type="checkbox"
                    checked={enabled}
                    disabled={isBusy}
                    onChange={(e) => updateProvider(meta.id, { enabled: e.target.checked })}
                  />
                  <span className="slider"></span>
                </label>
              </div>

              <div className="local-cli-card__status-row">
                <span className="local-cli-card__meta">
                  {installed
                    ? `${info?.version || info?.binary_path} · ${info?.model_count || 0} ${t('models')}`
                    : `${t('Install:')} ${info?.install_hint || meta.binary}`}
                </span>
                <div className="local-cli-card__actions">
                  <button
                    type="button"
                    className="test-button local-cli-btn"
                    onClick={() => handleRunTest(meta.id)}
                    disabled={!installed || isTesting}
                    title={installed ? t('Send a quick "Reply with OK." prompt through this CLI') : t('Install this CLI locally first')}
                  >
                    {isTesting ? t('Testing…') : t('Live Test')}
                  </button>
                  <button
                    type="button"
                    className="reset-defaults-button local-cli-btn"
                    onClick={() => setExpanded((prev) => ({ ...prev, [meta.id]: !prev[meta.id] }))}
                  >
                    {isExpanded ? t('Hide Options') : t('Options')}
                  </button>
                </div>
              </div>

              {!installed && info?.auth_hint && (
                <div className="local-cli-hint">{info.auth_hint}</div>
              )}

              {testRes && (
                <div className={`test-result ${testRes.success ? 'success' : 'error'}`}>
                  {testRes.success ? '✓ ' : '✕ '}
                  {testRes.message}
                  {testRes.latency_ms ? ` (${(testRes.latency_ms / 1000).toFixed(1)}s)` : ''}
                </div>
              )}

              {isExpanded && (
                <div className="local-cli-advanced">
                  <div className="local-cli-toggles">
                    <label className="local-cli-check">
                      <input
                        type="checkbox"
                        checked={readOnly}
                        disabled={isBusy}
                        onChange={(e) => updateProvider(meta.id, { read_only: e.target.checked })}
                      />
                      <span>
                        <strong>{t('Read-only safety mode')}</strong> — {t('allows reading project files without modifying disk')}
                      </span>
                    </label>
                    <label className="local-cli-check">
                      <input
                        type="checkbox"
                        checked={ephemeral}
                        disabled={isBusy}
                        onChange={(e) => updateProvider(meta.id, { ephemeral_sessions: e.target.checked })}
                      />
                      <span>
                        <strong>{t('Ephemeral CLI sessions')}</strong> — {t('leave off to capture resumable session IDs for one-click CLI handoff')}
                      </span>
                    </label>
                  </div>

                  <div className="local-cli-field-row">
                    <label>{t('Custom binary path (optional)')}</label>
                    <input
                      type="text"
                      placeholder={info?.binary_path || meta.binary}
                      value={draft.binary_path}
                      onChange={(e) =>
                        setDrafts((prev) => ({
                          ...prev,
                          [meta.id]: { ...draft, binary_path: e.target.value },
                        }))
                      }
                    />
                  </div>

                  <div className="local-cli-field-row">
                    <label>{t('Extra custom model IDs (comma-separated)')}</label>
                    <input
                      type="text"
                      placeholder="e.g. opus, gpt-5.4, gemini-3.1-pro-high"
                      value={draft.custom_models_text}
                      onChange={(e) =>
                        setDrafts((prev) => ({
                          ...prev,
                          [meta.id]: { ...draft, custom_models_text: e.target.value },
                        }))
                      }
                    />
                  </div>

                  <div className="local-cli-advanced__footer">
                    <button
                      type="button"
                      className="test-button local-cli-btn"
                      onClick={() => handleSaveAdvanced(meta.id)}
                      disabled={isBusy}
                    >
                      {isBusy ? t('Saving…') : t('Save CLI Options')}
                    </button>
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
