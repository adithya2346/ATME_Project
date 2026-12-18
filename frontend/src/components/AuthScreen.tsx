import { useState } from "react";
import { api, cookieSessionKey, type AuthSession } from "../lib/api";
import { scrubLegacySessionStorage } from "../lib/session";
import { Eye, EyeOff, ArrowRight, Mail, LockKeyhole } from "lucide-react";
import { Identity, Horizon } from "./EnergyKit";

export interface AuthScreenProps {
  dbStatus: string;
  globalError: string | null;
  onAuthenticated: (session: AuthSession) => void;
}

export function AuthScreen({
  dbStatus,
  globalError,
  onAuthenticated,
}: AuthScreenProps) {
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [visible, setVisible] = useState(false);
  const login = authMode === "login";

  return (
    <main id="main-content" className="access">
      <section className="landscape">
        <Identity />
        <div className="manifesto">
          <h1>
            Smart Energy.
            <br />
            <em>Smarter Living.</em>
          </h1>
          <p>Track your power use, forecast demand and find ways to save.</p>
        </div>
        <Horizon />
      </section>
      <section className="entry">
        <div className="entry-body">
          <h2>{login ? "Welcome back" : "Create your workspace"}</h2>
          <p>
            {login
              ? "Sign in to your energy dashboard."
              : "Set up your organization to start monitoring energy."}
          </p>
          <div className="modes">
            {(["login", "register"] as const).map((mode) => (
              <button
                key={mode}
                disabled={submitting}
                aria-pressed={authMode === mode}
                onClick={() => {
                  setAuthMode(mode);
                  setAuthError(null);
                  setVisible(false);
                  setPassword("");
                }}
              >
                {mode === "login" ? "Sign In" : "Create Organization"}
              </button>
            ))}
          </div>
          {globalError && (
            <div role="alert" className="notice">
              {globalError}
            </div>
          )}
          {dbStatus.includes("degraded") && !globalError && (
            <p role="status">Some services are unavailable.</p>
          )}
          <form
            className="space-y-3"
            onSubmit={async (e) => {
              e.preventDefault();
              setAuthError(null);
              if (!login && (!fullName.trim() || !orgName.trim())) {
                setAuthError("Enter your name and organization.");
                return;
              }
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
                onAuthenticated({
                  token: cookieSessionKey(res.user),
                  user: res.user,
                });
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
                  <span className="text-muted-foreground">
                    Organization name
                  </span>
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
            <label htmlFor="email">Work email</label>
            <div className="field">
              <Mail />
              <input
                id="email"
                required
                type="email"
                autoComplete="email"
                placeholder="you@company.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </div>
            <label htmlFor="secret">Password</label>
            <div className="field">
              <LockKeyhole />
              <input
                id="secret"
                required
                type={visible ? "text" : "password"}
                minLength={8}
                autoComplete={login ? "current-password" : "new-password"}
                placeholder={
                  login ? "Enter your password" : "At least 8 characters"
                }
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
              <button
                type="button"
                aria-label={visible ? "Hide password" : "Show password"}
                onClick={() => setVisible(!visible)}
              >
                {visible ? <EyeOff /> : <Eye />}
              </button>
            </div>
            {authError && (
              <p role="alert" className="notice">
                {authError}
              </p>
            )}
            <button
              className="action primary"
              disabled={submitting}
              type="submit"
            >
              {submitting
                ? "Authenticating…"
                : login
                  ? "Access Live Platform"
                  : "Create account"}
              <ArrowRight size={18} />
            </button>
          </form>
        </div>
      </section>
    </main>
  );
}
