"use client";

import { useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Eye, EyeOff, Clock3, AlertCircle, ArrowRight, Loader2 } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { usePageTitle } from "@/lib/pageTitles";
import { Logo } from "@/components/ui/Logo";
import { AuthBrandingPanel } from "@/components/auth/AuthBrandingPanel";
import { LocalAccounts, type PickedAccount } from "@/components/auth/LocalAccounts";
import { ADMIN_URL } from "@/lib/links";

export default function LoginPage() {
  usePageTitle("Sign In");
  const router = useRouter();
  const { login, logout } = useAuth();
  const [adminPortal, setAdminPortal] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [tenantSlug, setTenantSlug] = useState<string | undefined>(undefined);
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(true);
  const [error, setError] = useState("");
  const [pendingActivation, setPendingActivation] = useState(false);
  const [loading, setLoading] = useState(false);
  const [focusedField, setFocusedField] = useState<string | null>(null);
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);

  const redirectAfterLogin = () => {
    // Platform admins have their own portal on its own domain. Don't keep their session on this origin.
    const token = localStorage.getItem("onegemmy_token") ?? sessionStorage.getItem("onegemmy_token");
    let platformAdmin = false;
    if (token) {
      try {
        const c = JSON.parse(atob(token.split(".")[1]));
        platformAdmin = c?.role === "superadmin" && !c?.tenant_id;
      } catch { /* not decodable: treat as a normal user */ }
    }
    if (platformAdmin) {
      logout();
      setAdminPortal(true);
      setError("Platform administrators sign in on the admin portal.");
      return;
    }
    router.push("/dashboard");
  };

  const submitLogin = async (emailToUse: string, passwordToUse: string, slug: string | undefined) => {
    setError("");
    setPendingActivation(false);
    setLoading(true);
    const result = await login(emailToUse, passwordToUse, slug, rememberMe);
    if (result.ok) {
      redirectAfterLogin();
    } else if (result.pendingActivation) {
      setPendingActivation(true);
    } else {
      setError(result.error ?? "Invalid email or password");
    }
    setLoading(false);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    await submitLogin(email, password, tenantSlug);
  };

  const fillDemo = (account: PickedAccount, slug: string | undefined) => {
    setEmail(account.email);
    setPassword(account.password ?? "");
    setPendingActivation(false);
    setTenantSlug(slug);
    setError("");
    // A known demo password is filled in; for anyone else the password box is focused to type it.
    if (account.password) emailRef.current?.focus();
    else passwordRef.current?.focus();
  };

  return (
    <div className="min-h-screen flex">
      <AuthBrandingPanel />

      {/* Right - Form */}
      <div className="flex-1 flex items-center justify-center px-6 py-12 bg-card">
        <div className="w-full max-w-[380px]">
          {/* Mobile logo */}
          <div className="lg:hidden mb-10">
            <Logo size="md" />
          </div>

          <div className="mb-8">
            <h1 className="text-[26px] font-bold text-foreground tracking-tight">{pendingActivation ? "You’re almost ready" : "Welcome back"}</h1>
            <p className="text-sm text-muted mt-1.5">{pendingActivation ? "Your business account is awaiting activation" : "Sign in to your account to continue"}</p>
          </div>

          {pendingActivation && (
            <div role="status" aria-live="polite" className="mb-6 rounded-xl border border-border bg-surface p-6">
              <Clock3 size={24} aria-hidden="true" className="mb-4 text-muted" />
              <h2 className="text-lg font-semibold text-foreground">Welcome to Pesaa</h2>
              <p className="mt-2 text-sm text-foreground">Your registration is complete. Activation is the next step.</p>
              <p className="mt-2 text-sm text-muted">Our team will review your business account before you can sign in. There’s no need to register again.</p>
              <div className="mt-4 border-t border-border pt-4">
                <p className="text-sm text-muted">Have a question about getting started?</p>
                <a href="mailto:support@pesaa.io" className="mt-2 inline-flex min-h-11 items-center text-sm font-medium text-accent underline underline-offset-4 rounded-lg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent">Contact the Pesaa team</a>
              </div>
            </div>
          )}

          {error && (
            <div className="flex items-center gap-2.5 bg-red-50 border border-red-200 text-red-600 px-4 py-3 mb-6 text-sm rounded-lg">
              <AlertCircle size={16} className="flex-shrink-0" />
              {error}
            </div>
          )}

          {adminPortal && (
            <a href={`${ADMIN_URL}/login`} className="-mt-3 mb-5 inline-flex items-center gap-1 text-sm font-medium text-foreground underline">
              Go to the admin portal <ArrowRight size={14} />
            </a>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label className="block text-[13px] font-medium text-foreground mb-1.5">Email</label>
              <input
                ref={emailRef}
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                onFocus={() => setFocusedField("email")}
                onBlur={() => setFocusedField(null)}
                placeholder="you@company.com"
                required
                className={`w-full px-3.5 py-2.5 border rounded-lg text-base sm:text-sm text-foreground placeholder:text-muted/60 bg-surface/30 transition-all outline-none ${
                  focusedField === "email" ? "border-foreground/30 ring-2 ring-foreground/5" : "border-border"
                }`}
              />
            </div>
            <div>
              <label className="block text-[13px] font-medium text-foreground mb-1.5">Password</label>
              <div className="relative">
                <input
                  ref={passwordRef}
                  type={showPassword ? "text" : "password"}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  onFocus={() => setFocusedField("password")}
                  onBlur={() => setFocusedField(null)}
                  placeholder="Enter your password"
                  required
                  className={`w-full px-3.5 py-2.5 pr-10 border rounded-lg text-base sm:text-sm text-foreground placeholder:text-muted/60 bg-surface/30 transition-all outline-none ${
                    focusedField === "password" ? "border-foreground/30 ring-2 ring-foreground/5" : "border-border"
                  }`}
                />
                <button
                  type="button"
                  onClick={() => setShowPassword(!showPassword)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-muted hover:text-foreground transition-colors"
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <div className="flex items-center justify-between pt-0.5">
              <label className="flex items-center gap-2 text-sm text-foreground/60 cursor-pointer">
                <input
                  type="checkbox"
                  checked={rememberMe}
                  onChange={(e) => setRememberMe(e.target.checked)}
                  className="w-3.5 h-3.5 accent-accent"
                />
                Remember me
              </label>
              <Link href="/forgot-password" className="text-sm text-foreground/50 hover:text-foreground transition-colors">
                Forgot password?
              </Link>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="w-full bg-accent text-white py-2.5 rounded-lg text-sm font-medium hover:bg-accent/90 transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 mt-2"
            >
              {loading ? (
                <>
                  <Loader2 size={16} className="animate-spin" />
                  Signing in...
                </>
              ) : (
                <>
                  Sign In
                  <ArrowRight size={16} />
                </>
              )}
            </button>
          </form>

          {/* Demo accounts — development only */}
          {process.env.NODE_ENV !== "production" && (
            <>
              {/* Divider */}
              <div className="relative my-8">
                <div className="absolute inset-0 flex items-center">
                  <div className="w-full border-t border-border" />
                </div>
                <div className="relative flex justify-center">
                  <span className="bg-card px-3 text-xs text-muted">Quick login</span>
                </div>
              </div>

              <LocalAccounts disabled={loading} onPick={fillDemo} />
            </>
          )}

          <p className="text-sm text-muted text-center mt-8">
            Don&apos;t have an account?{" "}
            <Link href="/register" className="text-foreground font-medium hover:underline">
              Contact sales
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
