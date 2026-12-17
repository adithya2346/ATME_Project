import { useState } from "react";
import { api, cookieSessionKey, type AuthSession } from "../lib/api";
import { scrubLegacySessionStorage } from "../lib/session";
import { Backdrop, LogoMark, StatusBadge } from "./EnergixBrand";

export interface AuthScreenProps {
  dbStatus: string;
  globalError: string | null;
  onAuthenticated: (session: AuthSession) => void;
}

export function AuthScreen({ dbStatus, globalError, onAuthenticated }: AuthScreenProps) {
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  return (
    <div className="min-h-screen bg-background text-foreground relative">
      <Backdrop />
      <main id="main-content" className="mx-auto flex min-h-screen max-w-5xl items-center justify-center px-4 py-12">
        <div className="glass-panel w-full max-w-md rounded-3xl p-8 space-y-6">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <LogoMark />
              <div>
                <h1 className="text-lg font-semibold tracking-tight">ENERGIX AI 4.0</h1>
                <p className="text-xs text-muted-foreground">Universal Energy Intelligence &amp; NILM</p>
              </div>
            </div>
            <StatusBadge
              tone={dbStatus.startsWith("postgresql: ok") ? "glow" : "signal"}
              label={dbStatus.startsWith("postgresql: ok") ? "PostgreSQL Ready" : "Check Backend"}
            />
          </div>

          {globalError && (
            <div role="alert" className="rounded-xl border border-amber/30 bg-amber/10 px-3 py-2 text-xs text-amber">
              {globalError}
            </div>
          )}

          <div role="tablist" aria-label="Authentication mode" className="flex rounded-xl border border-hairline p-1 text-xs">
            <button
              type="button"
              role="tab"
              aria-selected={authMode === "login"}
              onClick={() => {
                setAuthMode("login");
                setAuthError(null);
              }}
              className={`min-h-[36px] flex-1 rounded-lg py-1.5 font-medium ${
                authMode === "login" ? "bg-glow text-black" : "text-muted-foreground"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={authMode === "register"}
              onClick={() => {
                setAuthMode("register");
                setAuthError(null);
              }}
              className={`min-h-[36px] flex-1 rounded-lg py-1.5 font-medium ${
                authMode === "register" ? "bg-glow text-black" : "text-muted-foreground"
              }`}
            >
              Create Organization
            </button>
          </div>

          <form
            className="space-y-3"
            onSubmit={async (e) => {
              e.preventDefault();
              setAuthError(null);
              setSubmitting(true);
              try {
                const res =
                  authMode === "login"
                    ? await api.login(email.trim(), password)
                    : await api.register({
                        email: email.trim(),
                        password,
                        full_name: fullName.trim(),
                        organization_name: orgName.trim(),
                      });
                scrubLegacySessionStorage();
                onAuthenticated({ token: cookieSessionKey(res.user), user: res.user });
              } catch (ex) {
                setAuthError((ex as Error).message);
              } finally {
                setSubmitting(false);
              }
            }}
          >
            {authMode === "register" && (
              <>
                <label className="block space-y-1 text-xs">
                  <span className="text-muted-foreground">Full name</span>
                  <input
                    required
                    placeholder="Full name"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="w-full rounded-xl border border-hairline bg-background px-3.5 py-2.5 text-sm text-foreground"
                  />
                </label>
                <label className="block space-y-1 text-xs">
                  <span className="text-muted-foreground">Organization name</span>
                  <input
                    required
                    placeholder="Organization name"
                    value={orgName}
                    onChange={(e) => setOrgName(e.target.value)}
                    className="w-full rounded-xl border border-hairline bg-background px-3.5 py-2.5 text-sm text-foreground"
                  />
                </label>
              </>
            )}
            <label className="block space-y-1 text-xs">
              <span className="text-muted-foreground">Work email</span>
              <input
                required
                type="email"
                placeholder="Work email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3.5 py-2.5 text-sm text-foreground"
              />
            </label>
            <label className="block space-y-1 text-xs">
              <span className="text-muted-foreground">Password</span>
              <input
                required
                type="password"
                minLength={8}
                placeholder="Password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full rounded-xl border border-hairline bg-background px-3.5 py-2.5 text-sm text-foreground"
              />
            </label>
            {authError && (
              <p role="alert" className="text-xs text-destructive">
                {authError}
              </p>
            )}
            <button
              type="submit"
              disabled={submitting}
              className="min-h-[44px] w-full rounded-xl bg-glow py-2.5 text-sm font-semibold text-black hover:opacity-90 disabled:opacity-50"
            >
              {submitting ? "Authenticating…" : "Access Live Platform"}
            </button>
          </form>
        </div>
      </main>
    </div>
  );
}
