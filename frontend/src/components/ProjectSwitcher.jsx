import React from 'react';
import { useI18n } from '../i18n';
import './ProjectSwitcher.css';

export default function ProjectSwitcher({
  projects = [],
  activeProjectId = null,
  onSelectProject,
  onManageProjects,
  filterByProject = false,
  onToggleFilterByProject,
}) {
  const { t } = useI18n();
  const activeProject = projects.find((p) => p.id === activeProjectId) || null;

  return (
    <div className="project-switcher">
      <div className="project-switcher__header">
        <span className="project-switcher__label">{t('Active Project')}</span>
        <button
          type="button"
          className="project-switcher__manage-btn"
          onClick={onManageProjects}
          title={t('Add or manage local projects')}
        >
          + {t('Projects')}
        </button>
      </div>

      <div className="project-switcher__control">
        <select
          aria-label={t('Active Project')}
          className="project-switcher__select"
          value={activeProjectId || ''}
          onChange={(e) => onSelectProject?.(e.target.value || null)}
        >
          <option value="">🌐 {t('General (No Project)')}</option>
          {projects.map((proj) => (
            <option key={proj.id} value={proj.id}>
              📁 {proj.name}{!proj.is_dir ? ` (${t('missing')})` : ''}
            </option>
          ))}
        </select>
      </div>

      {activeProject && (
        <div className="project-switcher__meta" title={activeProject.path}>
          <span className="project-switcher__path">{activeProject.path}</span>
          <label className="project-switcher__filter-toggle">
            <input
              type="checkbox"
              checked={filterByProject}
              onChange={(e) => onToggleFilterByProject?.(e.target.checked)}
            />
            <span>{t('Filter history')}</span>
          </label>
        </div>
      )}
    </div>
  );
}
