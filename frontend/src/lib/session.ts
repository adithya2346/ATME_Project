import { cookieSessionKey, type AuthSession } from './api';

export interface AuthMePayload {
  actor_id?: string;
  org_id?: string;
  role?: string;
  email?: string | null;
  full_name?: string | null;
}

export function scrubLegacySessionStorage(): void {
  try {
    localStorage.removeItem('energix_session');
    sessionStorage.removeItem('energix_session');
  } catch {
    // ignore storage access restrictions
  }
}

export function sessionFromMe(me: AuthMePayload | null | undefined): AuthSession | null {
  if (!me || typeof me !== 'object') return null;
  const id = typeof me.actor_id === 'string' ? me.actor_id.trim() : '';
  const orgId = typeof me.org_id === 'string' ? me.org_id.trim() : '';
  const role = typeof me.role === 'string' ? me.role.trim() : '';
  if (!id || !orgId || !role) return null;
  const user: AuthSession['user'] = {
    id,
    org_id: orgId,
    role,
    email: typeof me.email === 'string' && me.email.trim() ? me.email.trim() : id,
    full_name: typeof me.full_name === 'string' && me.full_name.trim() ? me.full_name.trim() : id,
  };
  return {
    token: cookieSessionKey(user),
    user,
  };
}
