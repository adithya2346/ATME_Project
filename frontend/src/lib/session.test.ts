import { afterEach, describe, expect, it } from 'vitest';
import { scrubLegacySessionStorage, sessionFromMe } from './session';

describe('cookie-backed authentication session helpers', () => {
  afterEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it('scrubs any legacy energix_session entries from browser web storage', () => {
    localStorage.setItem('energix_session', JSON.stringify({ token: 'leaked-jwt' }));
    sessionStorage.setItem('energix_session', JSON.stringify({ token: 'leaked-jwt' }));
    scrubLegacySessionStorage();
    expect(localStorage.getItem('energix_session')).toBeNull();
    expect(sessionStorage.getItem('energix_session')).toBeNull();
  });

  it('rejects incomplete server /auth/me payloads', () => {
    expect(sessionFromMe(null)).toBeNull();
    expect(sessionFromMe({})).toBeNull();
    expect(sessionFromMe({ actor_id: '', org_id: 'org1', role: 'owner' })).toBeNull();
  });

  it('hydrates an in-memory cookie sentinel session without storing JWTs', () => {
    const sess = sessionFromMe({
      actor_id: 'usr_123',
      org_id: 'org_abc',
      role: 'owner',
      email: 'lead@energix.test',
      full_name: 'Lead User',
    });
    expect(sess).toEqual({
      token: 'cookie:org_abc:usr_123',
      user: {
        id: 'usr_123',
        org_id: 'org_abc',
        role: 'owner',
        email: 'lead@energix.test',
        full_name: 'Lead User',
      },
    });
  });
});
