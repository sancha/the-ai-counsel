import React, { useCallback, useEffect, useRef, useState } from 'react';
import { api } from '../../api';
import { useI18n } from '../../i18n';
import './ProjectSettings.css';

const EMPTY_FORM = {
  name: '',
  path: '',
  description: '',
  instructions: '',
  read_only: true,
};

export default function ProjectSettings({ onProjectsChanged }) {
  const { t } = useI18n();
  const [projects, setProjects] = useState([]);
  const [activeProjectId, setActiveProjectId] = useState(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const onProjectsChangedRef = useRef(onProjectsChanged);

  useEffect(() => {
    onProjectsChangedRef.current = onProjectsChanged;
  }, [onProjectsChanged]);

  // Interactive folder browser state
  const [browserOpen, setBrowserOpen] = useState(false);
  const [browserData, setBrowserData] = useState(null);
  const [browserLoading, setBrowserLoading] = useState(false);

  const loadProjects = useCallback(async ({ silent = false } = {}) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      const data = await api.listProjects();
      const nextProjects = data.projects || [];
      const nextActiveId = data.active_project_id || null;
      setProjects(nextProjects);
      setActiveProjectId(nextActiveId);
      onProjectsChangedRef.current?.(nextProjects, nextActiveId);
    } catch (err) {
      setError(err.message || 'Failed to load projects');
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  const openBrowser = async (startPath = null) => {
    setBrowserOpen(true);
    setBrowserLoading(true);
    setError(null);
    try {
      const data = await api.browseDirectories(startPath || form.path || null);
      setBrowserData(data);
    } catch (err) {
      setError(err.message || 'Folder browser is available on localhost only');
      setBrowserOpen(false);
    } finally {
      setBrowserLoading(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!form.path.trim()) {
      setError(t('Project folder path is required.'));
      return;
    }
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const derivedName =
        form.name.trim() ||
        form.path.trim().replace(/[\\/]+$/, '').split(/[\\/]/).pop() ||
        'Project';
      const payload = {
        name: derivedName,
        path: form.path.trim(),
        description: form.description.trim(),
        instructions: form.instructions.trim(),
        read_only: form.read_only,
      };
      if (editingId) {
        await api.updateProject(editingId, payload);
        setNotice(t('Project updated.'));
      } else {
        const created = await api.createProject(payload);
        if (created?.project?.id) {
          await api.setActiveProject(created.project.id);
        }
        setNotice(t('Project added and selected as active workspace.'));
      }
      setForm(EMPTY_FORM);
      setEditingId(null);
      setBrowserOpen(false);
      await loadProjects({ silent: true });
    } catch (err) {
      setError(err.message || 'Failed to save project');
    } finally {
      setSaving(false);
    }
  };

  const handleEdit = (proj) => {
    setEditingId(proj.id);
    setForm({
      name: proj.name || '',
      path: proj.path || '',
      description: proj.description || '',
      instructions: proj.instructions || '',
      read_only: proj.read_only !== false,
    });
    setError(null);
    setNotice(null);
  };

  const handleCancelEdit = () => {
    setEditingId(null);
    setForm(EMPTY_FORM);
    setError(null);
  };

  const handleDelete = async (projectId) => {
    setError(null);
    setNotice(null);
    try {
      await api.deleteProject(projectId);
      if (editingId === projectId) {
        handleCancelEdit();
      }
      await loadProjects({ silent: true });
    } catch (err) {
      setError(err.message || 'Failed to remove project');
    }
  };

  const handleActivate = async (projectId) => {
    setError(null);
    try {
      await api.setActiveProject(projectId);
      await loadProjects({ silent: true });
    } catch (err) {
      setError(err.message || 'Failed to switch active project');
    }
  };

  return (
    <section className="settings-section project-settings">
      <h3>{t('Local Projects & Workspaces')}</h3>
      <p className="section-description">
        {t('Register local project folders so Claude Code, Codex, and Antigravity CLIs automatically run inside the selected repo and pick up CLAUDE.md, AGENTS.md, and GEMINI.md. Removing a project here never deletes files on disk.')}
      </p>

      {error && <div className="test-result error">{error}</div>}
      {notice && <div className="test-result success">✓ {notice}</div>}

      <form className="project-form-card" onSubmit={handleSubmit}>
        <h4>{editingId ? t('Edit Project') : t('Add Project Folder')}</h4>

        <div className="project-form-grid">
          <div className="project-field">
            <label>{t('Project Name')}</label>
            <input
              type="text"
              placeholder={t('e.g. my-saas-app (auto-filled from folder)')}
              value={form.name}
              onChange={(e) => setForm((prev) => ({ ...prev, name: e.target.value }))}
            />
          </div>

          <div className="project-field">
            <label>{t('Local Folder Path')} *</label>
            <div className="project-path-row">
              <input
                type="text"
                placeholder="/Users/you/code/my-project"
                value={form.path}
                onChange={(e) => setForm((prev) => ({ ...prev, path: e.target.value }))}
                required
              />
              <button
                type="button"
                className="reset-defaults-button"
                onClick={() => openBrowser(form.path || null)}
              >
                {t('Browse…')}
              </button>
            </div>
          </div>
        </div>

        {browserOpen && (
          <div className="folder-browser">
            <div className="folder-browser__bar">
              <span className="folder-browser__path" title={browserData?.current_path}>
                📁 {browserData?.current_path || t('Loading…')}
              </span>
              <div className="folder-browser__bar-actions">
                {browserData?.parent_path && (
                  <button
                    type="button"
                    className="reset-defaults-button folder-browser__btn"
                    onClick={() => openBrowser(browserData.parent_path)}
                    disabled={browserLoading}
                  >
                    ↑ {t('Up')}
                  </button>
                )}
                {browserData?.current_path && (
                  <button
                    type="button"
                    className="test-button folder-browser__btn"
                    onClick={() => {
                      const chosen = browserData.current_path;
                      const folderName = chosen.replace(/[\\/]+$/, '').split(/[\\/]/).pop() || '';
                      setForm((prev) => ({
                        ...prev,
                        path: chosen,
                        name: prev.name || folderName,
                      }));
                      setBrowserOpen(false);
                    }}
                  >
                    {t('Select This Folder')}
                  </button>
                )}
                <button
                  type="button"
                  className="reset-defaults-button folder-browser__btn"
                  onClick={() => setBrowserOpen(false)}
                >
                  ×
                </button>
              </div>
            </div>
            <div className="folder-browser__list">
              {browserLoading ? (
                <div className="folder-browser__empty">{t('Loading directories…')}</div>
              ) : (browserData?.entries || []).length === 0 ? (
                <div className="folder-browser__empty">{t('No subdirectories found.')}</div>
              ) : (
                browserData.entries.map((entry) => (
                  <div key={entry.path} className="folder-browser__item">
                    <button
                      type="button"
                      className="folder-browser__dir-btn"
                      onClick={() => openBrowser(entry.path)}
                    >
                      <span>📁 {entry.name}</span>
                      {entry.is_git_repo && <span className="project-chip git">git</span>}
                    </button>
                    <button
                      type="button"
                      className="folder-browser__pick-btn"
                      onClick={() => {
                        setForm((prev) => ({
                          ...prev,
                          path: entry.path,
                          name: prev.name || entry.name,
                        }));
                        setBrowserOpen(false);
                      }}
                    >
                      {t('Choose')}
                    </button>
                  </div>
                ))
              )}
            </div>
          </div>
        )}

        <div className="project-field">
          <label>{t('Short Description (optional)')}</label>
          <input
            type="text"
            placeholder={t('e.g. Next.js + FastAPI customer portal')}
            value={form.description}
            onChange={(e) => setForm((prev) => ({ ...prev, description: e.target.value }))}
          />
        </div>

        <div className="project-field">
          <label>{t('Per-Project Council Instructions (optional)')}</label>
          <textarea
            rows={2}
            placeholder={t('Extra guidance prepended whenever CLIs deliberate in this project (e.g. architecture constraints, preferred test commands)')}
            value={form.instructions}
            onChange={(e) => setForm((prev) => ({ ...prev, instructions: e.target.value }))}
          />
        </div>

        <label className="project-readonly-check">
          <input
            type="checkbox"
            checked={form.read_only}
            onChange={(e) => setForm((prev) => ({ ...prev, read_only: e.target.checked }))}
          />
          <span>
            <strong>{t('Read-only deliberation (recommended)')}</strong> — {t('CLIs can inspect files in this folder but cannot modify them during council runs')}
          </span>
        </label>

        <div className="project-form-actions">
          {editingId && (
            <button type="button" className="reset-defaults-button" onClick={handleCancelEdit}>
              {t('Cancel')}
            </button>
          )}
          <button type="submit" className="test-button" disabled={saving}>
            {saving ? t('Saving…') : editingId ? t('Update Project') : t('Add Project')}
          </button>
        </div>
      </form>

      <div className="project-list-wrap">
        <div className="project-list-header">
          <h4>{t('Saved Projects')} ({projects.length})</h4>
          {activeProjectId && (
            <button
              type="button"
              className="reset-defaults-button"
              onClick={() => handleActivate(null)}
            >
              {t('Switch to General (No Project)')}
            </button>
          )}
        </div>

        {loading ? (
          <div className="project-empty">{t('Loading projects…')}</div>
        ) : projects.length === 0 ? (
          <div className="project-empty">
            {t('No projects added yet. Add a local repository folder above to switch contexts cleanly between projects.')}
          </div>
        ) : (
          <div className="project-cards">
            {projects.map((proj) => {
              const isActive = proj.id === activeProjectId;
              return (
                <div key={proj.id} className={`project-card ${isActive ? 'active' : ''}`}>
                  <div className="project-card__main">
                    <div className="project-card__title-row">
                      <span className="project-card__name">📁 {proj.name}</span>
                      {isActive && <span className="project-chip active">{t('Active')}</span>}
                      {proj.read_only && <span className="project-chip readonly">🔒 {t('Read-only')}</span>}
                      {proj.is_git_repo && <span className="project-chip git">git</span>}
                      {!proj.is_dir && <span className="project-chip missing">{t('Path not found')}</span>}
                    </div>
                    <div className="project-card__path">{proj.path}</div>
                    {proj.description && <div className="project-card__desc">{proj.description}</div>}
                    {(proj.context_files || []).length > 0 && (
                      <div className="project-card__context">
                        {t('Detected:')} {(proj.context_files || []).join(', ')}
                      </div>
                    )}
                  </div>
                  <div className="project-card__actions">
                    {!isActive && (
                      <button
                        type="button"
                        className="test-button project-card__btn"
                        onClick={() => handleActivate(proj.id)}
                      >
                        {t('Use')}
                      </button>
                    )}
                    <button
                      type="button"
                      className="reset-defaults-button project-card__btn"
                      onClick={() => handleEdit(proj)}
                    >
                      {t('Edit')}
                    </button>
                    <button
                      type="button"
                      className="test-button danger project-card__btn"
                      onClick={() => handleDelete(proj.id)}
                    >
                      {t('Remove')}
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
