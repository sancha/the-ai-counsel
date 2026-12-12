/** Local subscription CLI providers (no API keys required). */

export const LOCAL_CLI_PROVIDERS = [
  {
    id: 'cli-claude',
    label: 'Claude Code CLI',
    shortLabel: 'Claude CLI',
    binary: 'claude',
    description: 'Uses your Claude Pro/Max subscription via the local claude CLI.',
    color: '#d97757',
    icon: '🧠',
  },
  {
    id: 'cli-codex',
    label: 'OpenAI Codex CLI',
    shortLabel: 'Codex CLI',
    binary: 'codex',
    description: 'Uses your ChatGPT Plus/Pro subscription via the local codex CLI.',
    color: '#10a37f',
    icon: '🤖',
  },
  {
    id: 'cli-agy',
    label: 'Antigravity CLI (Gemini)',
    shortLabel: 'Antigravity CLI',
    binary: 'agy',
    description: 'Uses your Google account (Free / Google AI Pro / Ultra) via the local agy CLI.',
    color: '#4285f4',
    icon: '✨',
  },
  {
    id: 'cli-gemini',
    label: 'Gemini CLI (Enterprise / API)',
    shortLabel: 'Gemini CLI',
    binary: 'gemini',
    description: 'Optional fallback for Gemini Code Assist Standard/Enterprise or API users.',
    color: '#34a853',
    icon: '💎',
  },
];

export const LOCAL_CLI_PREFIXES = LOCAL_CLI_PROVIDERS.map((p) => `${p.id}:`);

export function isLocalCliModel(model) {
  const id = typeof model === 'string' ? model : (model?.id || '');
  const source = typeof model === 'string' ? '' : (model?.source || '');
  return LOCAL_CLI_PREFIXES.some((p) => id.startsWith(p) || source === p.slice(0, -1));
}

export function hasAnyEnabledLocalCli(settings) {
  const ep = settings?.enabled_providers || {};
  return LOCAL_CLI_PROVIDERS.some((p) => Boolean(ep[p.id]));
}

export function filterLocalCliModels(directModels, settings) {
  const ep = settings?.enabled_providers || {};
  return (directModels || []).filter((model) => {
    const prefix = LOCAL_CLI_PREFIXES.find((p) => model.id?.startsWith(p));
    if (!prefix) return false;
    const providerId = prefix.slice(0, -1);
    return Boolean(ep[providerId]);
  });
}
