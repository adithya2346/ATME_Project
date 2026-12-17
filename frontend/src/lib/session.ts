import type { AuthSession } from './api';

export function readSession(raw: string | null): AuthSession | null {
  try {
    const value = JSON.parse(raw ?? 'null');
    if (!value || typeof value.token !== 'string' || !value.token.trim()) return null;
    if (!value.user || !['id', 'email', 'full_name', 'org_id', 'role'].every(
      key => typeof value.user[key] === 'string' && value.user[key].trim().length > 0,
    )) return null;
    return value as AuthSession;
  } catch {
    return null;
  }
}
