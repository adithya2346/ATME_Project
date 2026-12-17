import { describe, expect, it } from 'vitest';
import { readSession } from './session';

describe('stored authentication', () => {
  it('rejects corrupt JSON without crashing the login screen', () => {
    expect(readSession('{broken')).toBeNull();
  });
  it('rejects structurally invalid credentials', () => {
    for (const value of ['null', '{}', '{"token":"","user":{}}']) {
      expect(readSession(value)).toBeNull();
    }
  });
  it('restores a complete organization session', () => {
    const session = { token: 'credential', user: { id: 'u', email: 'a@b.com', full_name: 'A', org_id: 'org', role: 'admin' } };
    expect(readSession(JSON.stringify(session))).toEqual(session);
  });
});
