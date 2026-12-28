import { useState, type FormEvent, type ReactNode } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { BrandMark, Icon } from "@/components/icons/Icon";
import { ErrorBanner } from "@/components/ui/ErrorBanner";
import { StatusBadge } from "@/components/ui/StatusBadge";
import { authenticationApi } from "@/lib/api/endpoints/authenticationApi";
import { isAppClientError } from "@/lib/api/errorMapper";
import { useAuthSessionStore } from "@/stores/authSessionStore";
import type { AppClientError } from "@/types/api";

type AuthTab = "sign-in" | "register" | "invite" | "reset";

const TAB_FIELD_NAMES: Record<AuthTab, ReadonlySet<string>> = {
  "sign-in": new Set(["email", "password", "tenant_id"]),
  register: new Set([
    "tenant_code",
    "display_name",
    "primary_city",
    "primary_state",
    "owner_display_name",
    "owner_email",
    "owner_password",
  ]),
  invite: new Set(["token", "display_name", "password"]),
  reset: new Set(["email", "tenant_id", "token", "new_password"]),
};

function sanitizeNextPath(rawNext: string | null, isCustomer: boolean): string {
  const defaultPath = isCustomer ? "/portal" : "/workspace/leads";
  if (!rawNext || !rawNext.startsWith("/") || rawNext.startsWith("//")) {
    return defaultPath;
  }
  if (isCustomer && !rawNext.startsWith("/portal")) {
    return "/portal";
  }
  if (!isCustomer && rawNext.startsWith("/portal")) {
    return "/workspace/leads";
  }
  return rawNext;
}

export function AuthenticationPage({ initialTab = "sign-in" }: { initialTab?: AuthTab }): ReactNode {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const setSession = useAuthSessionStore((state) => state.setSession);

  const [activeTab, setActiveTab] = useState<AuthTab>(initialTab);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<AppClientError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Sign-in fields
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");
  const [loginTenantId, setLoginTenantId] = useState("");

  // Register dealership fields
  const [tenantCode, setTenantCode] = useState("");
  const [dealershipName, setDealershipName] = useState("");
  const [primaryCity, setPrimaryCity] = useState("");
  const [primaryState, setPrimaryState] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [ownerEmail, setOwnerEmail] = useState("");
  const [ownerPassword, setOwnerPassword] = useState("");

  // Accept invitation fields
  const [inviteToken, setInviteToken] = useState(() => searchParams.get("token") ?? "");
  const [inviteDisplayName, setInviteDisplayName] = useState("");
  const [invitePassword, setInvitePassword] = useState("");

  // Password reset fields
  const [resetEmail, setResetEmail] = useState("");
  const [resetTenantId, setResetTenantId] = useState("");
  const [resetToken, setResetToken] = useState("");
  const [resetNewPassword, setResetNewPassword] = useState("");

  const switchTab = (tab: AuthTab): void => {
    setActiveTab(tab);
    setError(null);
    setNotice(null);
  };

  const getFieldError = (field: string): string | undefined =>
    error?.fieldErrors.find((issue) => issue.field === field)?.message;

  const handleSignIn = async (event: FormEvent): Promise<void> => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setIsSubmitting(true);
    try {
      const parsedTenantId = loginTenantId.trim() ? Number(loginTenantId.trim()) : undefined;
      if (parsedTenantId !== undefined && (!Number.isInteger(parsedTenantId) || parsedTenantId <= 0)) {
        setError({
          status: 422,
          code: "validation_error",
          title: "Invalid dealership ID",
          message: "Dealership ID must be a positive whole number.",
          requestId: null,
          retryAfterSeconds: null,
          fieldErrors: [{ field: "tenant_id", message: "Enter a positive number." }],
          isNetworkError: false,
        });
        return;
      }
      const response = await authenticationApi.login({
        email: loginEmail.trim(),
        password: loginPassword,
        tenant_id: parsedTenantId,
        device_label: "IdatenOps Web",
      });
      setSession(response.tokens, response.user);
      const isCustomer = response.user.identity_type === "customer";
      navigate(sanitizeNextPath(searchParams.get("next"), isCustomer), { replace: true });
    } catch (caught) {
      if (isAppClientError(caught)) {
        setError(caught);
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleRegisterDealership = async (event: FormEvent): Promise<void> => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setIsSubmitting(true);
    try {
      const created = await authenticationApi.registerDealership({
        tenant_code: tenantCode.trim().toUpperCase(),
        display_name: dealershipName.trim(),
        primary_city: primaryCity.trim() || undefined,
        primary_state: primaryState.trim() || undefined,
        owner_display_name: ownerName.trim(),
        owner_email: ownerEmail.trim(),
        owner_password: ownerPassword,
      });
      setLoginEmail(ownerEmail.trim());
      setLoginTenantId(String(created.tenant_id));
      setOwnerPassword("");
      setActiveTab("sign-in");
      setNotice(
        `Dealership created (ID ${created.tenant_id}). Sign in with your owner credentials.`,
      );
    } catch (caught) {
      if (isAppClientError(caught)) {
        setError(caught);
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleAcceptInvite = async (event: FormEvent): Promise<void> => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setIsSubmitting(true);
    try {
      const profile = await authenticationApi.acceptInvitation({
        token: inviteToken.trim(),
        display_name: inviteDisplayName.trim(),
        password: invitePassword,
      });
      setLoginEmail(profile.email);
      setLoginTenantId(profile.tenant_id ? String(profile.tenant_id) : "");
      setInviteToken("");
      setInvitePassword("");
      setActiveTab("sign-in");
      setNotice("Account activated. You can now sign in.");
    } catch (caught) {
      if (isAppClientError(caught)) {
        setError(caught);
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResetRequest = async (event: FormEvent): Promise<void> => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setIsSubmitting(true);
    try {
      const parsedTenantId = resetTenantId.trim() ? Number(resetTenantId.trim()) : undefined;
      if (parsedTenantId !== undefined && (!Number.isInteger(parsedTenantId) || parsedTenantId <= 0)) {
        setError({
          status: 422,
          code: "validation_error",
          title: "Invalid dealership ID",
          message: "Dealership ID must be a positive whole number.",
          requestId: null,
          retryAfterSeconds: null,
          fieldErrors: [{ field: "tenant_id", message: "Enter a positive number." }],
          isNetworkError: false,
        });
        return;
      }
      const result = await authenticationApi.requestPasswordReset({
        email: resetEmail.trim(),
        tenant_id: parsedTenantId,
      });
      setNotice(result.message);
    } catch (caught) {
      if (isAppClientError(caught)) {
        setError(caught);
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleResetConfirm = async (event: FormEvent): Promise<void> => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setIsSubmitting(true);
    try {
      await authenticationApi.confirmPasswordReset({
        token: resetToken.trim(),
        new_password: resetNewPassword,
      });
      setResetToken("");
      setResetNewPassword("");
      setActiveTab("sign-in");
      setNotice("Password updated and prior sessions signed out. Sign in with your new password.");
    } catch (caught) {
      if (isAppClientError(caught)) {
        setError(caught);
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="auth-page">
      <header className="auth-topbar">
        <a className="brand-lockup" href="/auth/sign-in">
          <BrandMark brand="idatenops" size={40} />
          <span>
            Idaten<span className="brand-lockup-accent">Ops</span>
          </span>
        </a>
        <StatusBadge label="Multi-dealership isolated" tone="info" icon="tenant-shield" />
      </header>

      <div className="auth-grid">
        <section className="blueprint-card" aria-labelledby="auth-overview-heading">
          <StatusBadge label="Verified human sessions" tone="success" icon="shield-check" />
          <h1
            id="auth-overview-heading"
            style={{ margin: "12px 0 8px", font: "700 28px/1.2 var(--font-family-display)" }}
          >
            One workspace per dealership. Zero cross-tenant leakage.
          </h1>
          <p style={{ margin: 0, color: "var(--color-text-secondary)", fontSize: "14px" }}>
            Every sign-in binds strictly to one verified dealership workspace. Owners and buyers
            using the same email across multiple dealerships can specify their Dealership ID.
          </p>

          <div className="identity-guide-list" aria-label="Supported account types">
            <div className="identity-guide-row">
              <strong>Dealership Owner</strong>
              <StatusBadge label="Owner" tone="info" />
              <small>Full dealership visibility, business reports, policies, and AI kill switches.</small>
            </div>
            <div className="identity-guide-row">
              <strong>Dealership Staff</strong>
              <StatusBadge label="Staff" tone="success" />
              <small>Flexible permissions across leads, inventory, test drives, and approvals.</small>
            </div>
            <div className="identity-guide-row">
              <strong>Buyer Portal</strong>
              <StatusBadge label="Buyer" tone="neutral" />
              <small>Isolated showroom browsing, comparisons, enquiries, and support threads.</small>
            </div>
            <div className="identity-guide-row">
              <strong>Agent Savitar &amp; Automated Jobs</strong>
              <StatusBadge label="Non-interactive" tone="agent" />
              <small>Machine identities cannot sign in interactively or approve proposals.</small>
            </div>
          </div>

          <div className="savitar-guard-note">
            <BrandMark brand="savitar" size={30} />
            <div>
              <strong>Human-in-the-loop by design</strong>
              <div>
                Access tokens stay strictly in memory. Savitar drafts and explains — signed-in
                human staff always approve business actions.
              </div>
            </div>
          </div>
        </section>

        <section className="blueprint-card" aria-label="Authentication forms">
          <div className="auth-tabs" role="tablist" aria-label="Account actions">
            {(
              [
                ["sign-in", "Sign in"],
                ["register", "New dealership"],
                ["invite", "Accept invite"],
                ["reset", "Reset password"],
              ] as const
            ).map(([tabId, label]) => (
              <button
                key={tabId}
                type="button"
                role="tab"
                className="auth-tab-btn"
                aria-selected={activeTab === tabId}
                onClick={() => switchTab(tabId)}
              >
                {label}
              </button>
            ))}
          </div>

          {notice ? (
            <div className="alert-banner alert-banner-success" role="status" style={{ marginBottom: "14px" }}>
              <div style={{ display: "flex", gap: "8px", alignItems: "center" }}>
                <Icon name="check" size={16} />
                <span>{notice}</span>
              </div>
            </div>
          ) : null}

          {error ? (
            <div style={{ marginBottom: "14px" }}>
              <ErrorBanner
                error={error}
                showFieldErrors={error.fieldErrors.some(
                  (issue) => !TAB_FIELD_NAMES[activeTab].has(issue.field),
                )}
              />
            </div>
          ) : null}

          {activeTab === "sign-in" ? (
            <form className="form-stack" onSubmit={(e) => void handleSignIn(e)} noValidate>
              <div className="field-group">
                <label className="field-label" htmlFor="login-email">
                  Email address
                </label>
                <input
                  id="login-email"
                  type="email"
                  autoComplete="email"
                  className="field-input"
                  value={loginEmail}
                  onChange={(e) => setLoginEmail(e.target.value)}
                  aria-invalid={Boolean(getFieldError("email"))}
                  required
                />
                {getFieldError("email") ? <span className="field-error">{getFieldError("email")}</span> : null}
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="login-password">
                  Password
                </label>
                <input
                  id="login-password"
                  type="password"
                  autoComplete="current-password"
                  className="field-input"
                  value={loginPassword}
                  onChange={(e) => setLoginPassword(e.target.value)}
                  aria-invalid={Boolean(getFieldError("password"))}
                  required
                />
                {getFieldError("password") ? <span className="field-error">{getFieldError("password")}</span> : null}
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="login-tenant-id">
                  Dealership ID <span className="field-label-hint">Optional — needed if email exists in multiple dealerships</span>
                </label>
                <input
                  id="login-tenant-id"
                  type="number"
                  min={1}
                  inputMode="numeric"
                  className="field-input"
                  value={loginTenantId}
                  onChange={(e) => setLoginTenantId(e.target.value)}
                  aria-invalid={Boolean(getFieldError("tenant_id"))}
                  placeholder="e.g. 1"
                />
                {getFieldError("tenant_id") ? <span className="field-error">{getFieldError("tenant_id")}</span> : null}
              </div>

              <button type="submit" className="btn btn-primary btn-full" disabled={isSubmitting}>
                {isSubmitting ? "Signing in…" : "Sign in"}
              </button>
            </form>
          ) : null}

          {activeTab === "register" ? (
            <form className="form-stack" onSubmit={(e) => void handleRegisterDealership(e)} noValidate>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1.5fr", gap: "12px" }}>
                <div className="field-group">
                  <label className="field-label" htmlFor="reg-code">
                    Dealership code
                  </label>
                  <input
                    id="reg-code"
                    className="field-input"
                    value={tenantCode}
                    onChange={(e) => setTenantCode(e.target.value)}
                    aria-invalid={Boolean(getFieldError("tenant_code"))}
                    placeholder="DELHI01"
                    required
                  />
                  {getFieldError("tenant_code") ? <span className="field-error">{getFieldError("tenant_code")}</span> : null}
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="reg-name">
                    Dealership name
                  </label>
                  <input
                    id="reg-name"
                    className="field-input"
                    value={dealershipName}
                    onChange={(e) => setDealershipName(e.target.value)}
                    aria-invalid={Boolean(getFieldError("display_name"))}
                    placeholder="Apex Pre-Owned Motors"
                    required
                  />
                  {getFieldError("display_name") ? <span className="field-error">{getFieldError("display_name")}</span> : null}
                </div>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "12px" }}>
                <div className="field-group">
                  <label className="field-label" htmlFor="reg-city">City</label>
                  <input
                    id="reg-city"
                    className="field-input"
                    value={primaryCity}
                    onChange={(e) => setPrimaryCity(e.target.value)}
                    aria-invalid={Boolean(getFieldError("primary_city"))}
                    placeholder="Gurugram"
                  />
                  {getFieldError("primary_city") ? <span className="field-error">{getFieldError("primary_city")}</span> : null}
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="reg-state">State</label>
                  <input
                    id="reg-state"
                    className="field-input"
                    value={primaryState}
                    onChange={(e) => setPrimaryState(e.target.value)}
                    aria-invalid={Boolean(getFieldError("primary_state"))}
                    placeholder="Haryana"
                  />
                  {getFieldError("primary_state") ? <span className="field-error">{getFieldError("primary_state")}</span> : null}
                </div>
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="reg-owner-name">Owner full name</label>
                <input
                  id="reg-owner-name"
                  className="field-input"
                  value={ownerName}
                  onChange={(e) => setOwnerName(e.target.value)}
                  aria-invalid={Boolean(getFieldError("owner_display_name"))}
                  required
                />
                {getFieldError("owner_display_name") ? <span className="field-error">{getFieldError("owner_display_name")}</span> : null}
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="reg-owner-email">Owner email</label>
                <input
                  id="reg-owner-email"
                  type="email"
                  className="field-input"
                  value={ownerEmail}
                  onChange={(e) => setOwnerEmail(e.target.value)}
                  aria-invalid={Boolean(getFieldError("owner_email"))}
                  required
                />
                {getFieldError("owner_email") ? <span className="field-error">{getFieldError("owner_email")}</span> : null}
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="reg-owner-password">
                  Password <span className="field-label-hint">10–72 bytes, mix letters &amp; digits/symbols</span>
                </label>
                <input
                  id="reg-owner-password"
                  type="password"
                  autoComplete="new-password"
                  className="field-input"
                  value={ownerPassword}
                  onChange={(e) => setOwnerPassword(e.target.value)}
                  aria-invalid={Boolean(getFieldError("owner_password"))}
                  required
                />
                {getFieldError("owner_password") ? <span className="field-error">{getFieldError("owner_password")}</span> : null}
              </div>
              <button type="submit" className="btn btn-primary btn-full" disabled={isSubmitting}>
                {isSubmitting ? "Creating workspace…" : "Create dealership workspace"}
              </button>
            </form>
          ) : null}

          {activeTab === "invite" ? (
            <form className="form-stack" onSubmit={(e) => void handleAcceptInvite(e)} noValidate>
              <div className="field-group">
                <label className="field-label" htmlFor="inv-token">Invitation token</label>
                <input
                  id="inv-token"
                  className="field-input mono"
                  value={inviteToken}
                  onChange={(e) => setInviteToken(e.target.value)}
                  aria-invalid={Boolean(getFieldError("token"))}
                  required
                />
                {getFieldError("token") ? <span className="field-error">{getFieldError("token")}</span> : null}
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="inv-name">Your full name</label>
                <input
                  id="inv-name"
                  className="field-input"
                  value={inviteDisplayName}
                  onChange={(e) => setInviteDisplayName(e.target.value)}
                  aria-invalid={Boolean(getFieldError("display_name"))}
                  required
                />
                {getFieldError("display_name") ? <span className="field-error">{getFieldError("display_name")}</span> : null}
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="inv-password">
                  Choose password <span className="field-label-hint">10–72 bytes, mix letters &amp; digits/symbols</span>
                </label>
                <input
                  id="inv-password"
                  type="password"
                  autoComplete="new-password"
                  className="field-input"
                  value={invitePassword}
                  onChange={(e) => setInvitePassword(e.target.value)}
                  aria-invalid={Boolean(getFieldError("password"))}
                  required
                />
                {getFieldError("password") ? <span className="field-error">{getFieldError("password")}</span> : null}
              </div>
              <button type="submit" className="btn btn-primary btn-full" disabled={isSubmitting}>
                {isSubmitting ? "Activating account…" : "Activate account"}
              </button>
            </form>
          ) : null}

          {activeTab === "reset" ? (
            <div className="form-stack">
              <form className="form-stack" onSubmit={(e) => void handleResetRequest(e)} noValidate>
                <div className="field-group">
                  <label className="field-label" htmlFor="reset-email">Account email</label>
                  <input
                    id="reset-email"
                    type="email"
                    className="field-input"
                    value={resetEmail}
                    onChange={(e) => setResetEmail(e.target.value)}
                    aria-invalid={Boolean(getFieldError("email"))}
                    required
                  />
                  {getFieldError("email") ? <span className="field-error">{getFieldError("email")}</span> : null}
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="reset-tenant-id">
                    Dealership ID <span className="field-label-hint">Optional</span>
                  </label>
                  <input
                    id="reset-tenant-id"
                    type="number"
                    min={1}
                    className="field-input"
                    value={resetTenantId}
                    onChange={(e) => setResetTenantId(e.target.value)}
                    aria-invalid={Boolean(getFieldError("tenant_id"))}
                  />
                  {getFieldError("tenant_id") ? <span className="field-error">{getFieldError("tenant_id")}</span> : null}
                </div>
                <button type="submit" className="btn btn-full" disabled={isSubmitting}>
                  Request reset link
                </button>
              </form>

              <hr style={{ border: 0, borderTop: "1px solid var(--color-border-subtle)", margin: "4px 0" }} />

              <form className="form-stack" onSubmit={(e) => void handleResetConfirm(e)} noValidate>
                <div className="field-group">
                  <label className="field-label" htmlFor="reset-token">Reset token</label>
                  <input
                    id="reset-token"
                    className="field-input mono"
                    value={resetToken}
                    onChange={(e) => setResetToken(e.target.value)}
                    aria-invalid={Boolean(getFieldError("token"))}
                    required
                  />
                  {getFieldError("token") ? <span className="field-error">{getFieldError("token")}</span> : null}
                </div>
                <div className="field-group">
                  <label className="field-label" htmlFor="reset-new-password">New password</label>
                  <input
                    id="reset-new-password"
                    type="password"
                    autoComplete="new-password"
                    className="field-input"
                    value={resetNewPassword}
                    onChange={(e) => setResetNewPassword(e.target.value)}
                    aria-invalid={Boolean(getFieldError("new_password"))}
                    required
                  />
                  {getFieldError("new_password") ? <span className="field-error">{getFieldError("new_password")}</span> : null}
                </div>
                <button type="submit" className="btn btn-primary btn-full" disabled={isSubmitting}>
                  Update password
                </button>
              </form>
            </div>
          ) : null}
        </section>
      </div>
    </div>
  );
}
