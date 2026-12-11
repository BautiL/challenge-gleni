/**
 * Runtime configuration for the frontend.
 *
 * Values come from Vite environment variables so the same build can target a
 * local backend, a staging deployment or production.
 */

const configuredBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim();
const configuredUserId = Number.parseInt(import.meta.env.VITE_USER_ID ?? '', 10);
const configuredProfileName = import.meta.env.VITE_AGENT_PROFILE_NAME?.trim();

function normalizeApiBaseUrl(value: string): string {
  if (/^https?:\/\//i.test(value)) {
    return value.replace(/\/+$/, '');
  }

  const protocol = /^(?:localhost|127\.0\.0\.1)(?::\d+)?(?:\/|$)/i.test(value)
    ? 'http'
    : 'https';
  return `${protocol}://${value}`.replace(/\/+$/, '');
}

export const API_BASE_URL = normalizeApiBaseUrl(
  configuredBaseUrl && configuredBaseUrl.length > 0
    ? configuredBaseUrl
    : 'http://127.0.0.1:8000',
);

export const USER_ID =
  Number.isFinite(configuredUserId) && configuredUserId > 0
    ? configuredUserId
    : 1;

export const AGENT_PROFILE_NAME =
  configuredProfileName && configuredProfileName.length > 0
    ? configuredProfileName
    : 'adoption-agent';

export const CONVERSATION_STORAGE_KEY = 'pet-adoption-chat:conversation-id';
