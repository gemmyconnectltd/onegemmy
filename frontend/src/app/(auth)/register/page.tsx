"use client";

import { useEffect, useRef, useState } from "react";
import { CountrySelect } from "@/components/auth/CountrySelect";
import { SITE_URL } from "@/lib/links";
import Link from "next/link";
import { useRouter } from "next/navigation";
import worldCountriesData from "world-countries";
import {
  AlertCircle, ArrowRight, Loader2, Check, Eye, EyeOff,
} from "lucide-react";
import { useAuth } from "@/lib/auth";
import { usePageTitle } from "@/lib/pageTitles";
import { Logo } from "@/components/ui/Logo";
import { AuthBrandingPanel } from "@/components/auth/AuthBrandingPanel";

// ── Personal-info step reference data (still UI-only — see handleSubmit) ──
// Full ISO country list (name, flag, dial code, currency) from the
// `world-countries` package — a static, offline dataset rather than a live
// API call, since a signup form shouldn't depend on a third-party API's
// uptime just to render a dropdown. The platform supports every currency in
// this same dataset end-to-end (matches backend SUPPORTED_CURRENCIES), so a
// country's own currency is always the one detected — see handleSubmit for
// the server-side re-validation that never trusts this at face value.

function countryDialCode(idd?: { root?: string; suffixes?: string[] }): string {
  if (!idd?.root) return "";
  // Countries sharing one calling code (e.g. the US/Canada/Caribbean under
  // NANP's "+1") have many suffixes for area codes — the country code alone
  // is what a phone-number-country selector actually needs there.
  if (!idd.suffixes || idd.suffixes.length !== 1) return idd.root;
  return `${idd.root}${idd.suffixes[0]}`;
}

const COUNTRIES = worldCountriesData
  .map((c) => ({
    name: c.name.common,
    code: c.cca2,
    dial: countryDialCode(c.idd),
    currency: Object.keys(c.currencies ?? {})[0],
  }))
  .filter((c) => c.dial)
  .sort((a, b) => a.name.localeCompare(b.name));

const inputClass = (focused: boolean) =>
  `w-full px-3.5 py-2.5 border rounded-lg text-base sm:text-sm text-foreground placeholder:text-muted/60 bg-surface/30 transition-all outline-none ${
    focused ? "border-foreground/30 ring-2 ring-foreground/5" : "border-border"
  }`;

const VISITOR_KEY = "pesaa_vid";

/** `vid` arrives on the link from the marketing website; kept for the tab so a reload or step change keeps it. */
function readVisitorId(): string | undefined {
  try {
    return sessionStorage.getItem(VISITOR_KEY) ?? undefined;
  } catch {
    return undefined;
  }
}

export default function RegisterPage() {
  usePageTitle("Create Account");
  const router = useRouter();
  const { register } = useAuth();

  // Step 1 — Personal information
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  const [preferredContact, setPreferredContact] = useState<"email" | "phone" | "whatsapp" | "all">("whatsapp");
  const [countryName, setCountryName] = useState("");
  const countryEdited = useRef(false);
  const chooseCountry = (name: string) => { countryEdited.current = true; setCountryName(name); };
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [showConfirmPassword, setShowConfirmPassword] = useState(false);

  const [agree, setAgree] = useState(false);
  const [error, setError] = useState("");
  const [phoneError, setPhoneError] = useState("");
  const [loading, setLoading] = useState(false);
  const [focusedField, setFocusedField] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  const handlePhoneChange = (raw: string) => {
    const cleaned = raw.replace(/[^0-9\s\-]/g, "");
    setPhone(cleaned);
    const digits = cleaned.replace(/\D/g, "");
    if (cleaned.length === 0) { setPhoneError(""); return; }
    if (digits.length < 6)  { setPhoneError("Too short — minimum 6 digits"); return; }
    if (digits.length > 15) { setPhoneError("Too long — maximum 15 digits"); return; }
    setPhoneError("");
  };

  const phoneDigits = phone.replace(/\D/g, "");
  const phoneValid = phoneDigits.length >= 6 && phoneDigits.length <= 15;

  // Name validation — letters, spaces, hyphens, apostrophes only
  const nameValid = (v: string) => v.trim().length >= 2 && /^[\p{L}\s'\-]+$/u.test(v.trim());
  const emailValid = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(v);

  // Best-effort: default Country (and, since they share `countryName`, the
  // phone country-code) to wherever the visitor actually is, via IP
  // geolocation. Never blocks or errors the form — a slow/failed/unmatched
  // lookup just leaves the field for them to pick manually, same as today.
  useEffect(() => {
    const vid = new URLSearchParams(window.location.search).get("vid");
    if (!vid || !/^[A-Za-z0-9-]{16,64}$/.test(vid)) return;
    try {
      sessionStorage.setItem(VISITOR_KEY, vid);
    } catch {
      /* attribution is optional */
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 4000);
    fetch("https://ipwho.is/", { signal: controller.signal, credentials: "omit", referrerPolicy: "no-referrer" })
      .then((res) => { if (!res.ok) throw new Error("Location unavailable"); return res.json(); })
      .then((data: { success?: boolean; country?: string; country_code?: string }) => {
        if (!data.success || !data.country_code) throw new Error("Location unavailable");
        const match = COUNTRIES.find((c) => c.code === data.country_code?.toUpperCase());
        if (match && !countryEdited.current) setCountryName((current) => current || match.name);
      })
      .catch(() => {
        // Browser region is only a best-effort fallback, never an asserted physical location.
        for (const language of navigator.languages) {
          const region = new Intl.Locale(language).region;
          const match = COUNTRIES.find(country => country.code === region);
          if (match && !countryEdited.current) {
            setCountryName(current => current || match.name);
            break;
          }
        }
      })
      .finally(() => clearTimeout(timeout));
    return () => {
      clearTimeout(timeout);
      controller.abort();
    };
  }, []);

  const selectedCountry = COUNTRIES.find((c) => c.name === countryName);

  const passwordChecks = [
    { label: "At least 8 characters", met: password.length >= 8 },
    { label: "Contains a number", met: /\d/.test(password) },
    { label: "Contains uppercase letter", met: /[A-Z]/.test(password) },
    { label: "Passwords match", met: password.length > 0 && password === confirmPassword },
  ];
  const passwordValid = passwordChecks.every((c) => c.met);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nameValid(firstName)) { setError("First name must be at least 2 letters (no numbers or symbols)"); return; }
    if (!nameValid(lastName))  { setError("Last name must be at least 2 letters (no numbers or symbols)"); return; }
    if (!emailValid(email))    { setError("Please enter a valid email address"); return; }
    if (!countryName)          { setError("Please select your country"); return; }
    if (!phone)                { setError("Please enter your phone number"); return; }
    if (!phoneValid)           { setError(phoneError || "Please enter a valid phone number"); return; }
    if (!passwordValid)        { setError("Please meet all password requirements below"); return; }
    if (!agree)                { setError("Please agree to the Terms and Privacy Policy"); return; }
    setError("");
    setLoading(true);
    // Only the person is asked here; the business itself is described in onboarding (Business details). Phone and
    // country map to the business's own phone/country columns on Tenant (see backend auth.service.register).
    const dialCode = selectedCountry?.dial ?? "";
    const result = await register({
      fullName: `${firstName} ${lastName}`.trim(),
      email,
      password,
      country: countryName || undefined,
      currency: selectedCountry?.currency,
      phone: phone ? `${dialCode} ${phone}`.trim() : undefined,
      visitorId: readVisitorId(),
      preferredContact,
    });
    if (result.ok) {
      if (result.pending) {
        setPending(true);
      } else {
        router.push("/onboarding");
      }
    } else {
      setError(result.error ?? "Registration failed. Please try again.");
    }
    setLoading(false);
  };

  return (
    <div className="min-h-screen flex">
      <AuthBrandingPanel />

      {/* Right - Form */}
      <div className="flex-1 flex items-center justify-center px-6 py-12 bg-card overflow-y-auto">
        <div className="w-full max-w-105">
          <div className="lg:hidden mb-10">
            <Logo size="md" />
          </div>

          {pending ? (
            <div className="text-center">
              <div className="w-14 h-14 rounded-full bg-emerald-500/10 flex items-center justify-center mx-auto mb-5">
                <Check size={26} className="text-emerald-500" />
              </div>
              <h1 className="text-[22px] font-bold text-foreground tracking-tight">Registration received</h1>
              <p className="text-sm text-muted mt-2 leading-relaxed">
                Thanks for signing up! Your account is
                pending approval — we&apos;ll email <strong className="text-foreground">{email}</strong> once it&apos;s
                activated. You can then sign in with the password you just created.
              </p>
              <Link href="/login" className="inline-block mt-6 text-sm text-foreground font-medium hover:underline">
                Back to sign in
              </Link>
            </div>
          ) : (
          <>
          <div className="mb-7">
            <h1 className="text-[26px] font-bold text-foreground tracking-tight">Create your account</h1>
            <p className="text-sm text-muted mt-1.5">Start with your details. You’ll set up your business next.</p>
          </div>

          {error && (
            <div className="flex items-center gap-2.5 bg-red-50 border border-red-200 text-red-600 px-4 py-3 mb-6 text-sm rounded-lg">
              <AlertCircle size={16} className="flex-shrink-0" />
              {error}
            </div>
          )}

            <form onSubmit={handleSubmit} className="space-y-4" noValidate>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[13px] font-medium text-foreground mb-1.5">First Name *</label>
                  <input
                    type="text"
                    value={firstName}
                    onChange={(e) => setFirstName(e.target.value)}
                    onFocus={() => setFocusedField("firstName")}
                    onBlur={() => setFocusedField(null)}
                    placeholder="John"
                    required
                    autoFocus
                    className={`${inputClass(focusedField === "firstName")} ${firstName && !nameValid(firstName) ? "!border-red-400" : firstName && nameValid(firstName) ? "!border-emerald-500" : ""}`}
                  />
                  {firstName && !nameValid(firstName) && (
                    <p className="text-[11px] text-red-500 mt-1 flex items-center gap-1"><AlertCircle size={11} /> Letters only, min 2 chars</p>
                  )}
                </div>
                <div>
                  <label className="block text-[13px] font-medium text-foreground mb-1.5">Last Name *</label>
                  <input
                    type="text"
                    value={lastName}
                    onChange={(e) => setLastName(e.target.value)}
                    onFocus={() => setFocusedField("lastName")}
                    onBlur={() => setFocusedField(null)}
                    placeholder="Doe"
                    required
                    className={`${inputClass(focusedField === "lastName")} ${lastName && !nameValid(lastName) ? "!border-red-400" : lastName && nameValid(lastName) ? "!border-emerald-500" : ""}`}
                  />
                  {lastName && !nameValid(lastName) && (
                    <p className="text-[11px] text-red-500 mt-1 flex items-center gap-1"><AlertCircle size={11} /> Letters only, min 2 chars</p>
                  )}
                </div>
              </div>

              <div>
                <label className="block text-[13px] font-medium text-foreground mb-1.5">Phone Number *</label>
                <div className="flex gap-2">
                  <div className="w-32 shrink-0">
                    <CountrySelect countries={COUNTRIES} value={countryName} onChange={chooseCountry} phone />
                  </div>
                  <input
                    type="tel"
                    value={phone}
                    onChange={(e) => handlePhoneChange(e.target.value)}
                    onFocus={() => setFocusedField("phone")}
                    onBlur={() => setFocusedField(null)}
                    placeholder="712 123 456"
                    required
                    inputMode="numeric"
                    className={`${inputClass(focusedField === "phone")} ${phoneError ? "!border-red-400" : phone && phoneValid ? "!border-emerald-500" : ""}`}
                  />
                </div>
                {phoneError && (
                  <p className="text-[11px] text-red-500 mt-1.5 flex items-center gap-1">
                    <AlertCircle size={11} className="shrink-0" /> {phoneError}
                  </p>
                )}
                {!phoneError && phone && phoneValid && (
                  <p className="text-[11px] text-emerald-600 mt-1.5 flex items-center gap-1">
                    <Check size={11} className="shrink-0" /> Valid phone number
                  </p>
                )}
              </div>

              <div>
                <label className="block text-[13px] font-medium text-foreground mb-1.5">Email *</label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  onFocus={() => setFocusedField("email")}
                  onBlur={() => setFocusedField(null)}
                  placeholder="you@company.com"
                  required
                  className={`${inputClass(focusedField === "email")} ${email && !emailValid(email) ? "!border-red-400" : email && emailValid(email) ? "!border-emerald-500" : ""}`}
                />
                {email && !emailValid(email) && (
                  <p className="text-[11px] text-red-500 mt-1 flex items-center gap-1"><AlertCircle size={11} /> Enter a valid email address</p>
                )}
              </div>

              <fieldset aria-describedby="contact-preference-help">
                <legend className="block text-[13px] font-medium text-foreground mb-2">How should we contact you? *</legend>
                <div className="grid grid-cols-2 gap-2">
                  {([["whatsapp", "WhatsApp"], ["phone", "Phone call"], ["email", "Email"], ["all", "All"]] as const).map(([value, label]) => (
                    <label key={value} className={`flex min-h-11 min-w-0 cursor-pointer items-center rounded-lg border px-3 py-2.5 transition-colors focus-within:outline-2 focus-within:outline-offset-2 focus-within:outline-accent ${preferredContact === value ? "border-accent bg-accent/5" : "border-border hover:border-foreground/20"}`}>
                      <span className="flex min-w-0 items-center gap-2 whitespace-nowrap text-[13px] font-medium text-foreground">
                        <input type="radio" name="preferred_contact" value={value} checked={preferredContact === value} onChange={() => setPreferredContact(value)} className="h-4 w-4 shrink-0 accent-[var(--accent)]" />
                        {label}
                      </span>
                    </label>
                  ))}
                </div>
                <p id="contact-preference-help" className="mt-2 text-xs leading-5 text-muted">Choose one. All means WhatsApp, phone call or email.</p>
              </fieldset>

              <div>
                <label className="block text-[13px] font-medium text-foreground mb-1.5">Country *</label>
                <CountrySelect countries={COUNTRIES} value={countryName} onChange={chooseCountry} />
                <p className="mt-1.5 text-xs text-muted">Suggested from your location when available. Change it if needed.</p>
                {selectedCountry && (
                  <p className="text-xs text-muted mt-2">
                    {selectedCountry.currency ? (
                      <>
                        Your business currency will be set to{" "}
                        <span className="font-mono font-semibold text-foreground bg-surface border border-border rounded px-1.5 py-0.5">{selectedCountry.currency}</span>
                      </>
                    ) : (
                      "This country's currency isn't supported yet — your business will default to RWF."
                    )}
                  </p>
                )}
              </div>

              <div>
                <label className="block text-[13px] font-medium text-foreground mb-1.5">Password *</label>
                <div className="relative">
                  <input
                    type={showPassword ? "text" : "password"}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    onFocus={() => setFocusedField("password")}
                    onBlur={() => setFocusedField(null)}
                    placeholder="Create a strong password"
                    required
                    minLength={8}
                    className={`${inputClass(focusedField === "password")} pr-10`}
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

              <div>
                <label className="block text-[13px] font-medium text-foreground mb-1.5">Confirm Password *</label>
                <div className="relative">
                  <input
                    type={showConfirmPassword ? "text" : "password"}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    onFocus={() => setFocusedField("confirmPassword")}
                    onBlur={() => setFocusedField(null)}
                    placeholder="Confirm your password"
                    required
                    className={`${inputClass(focusedField === "confirmPassword")} pr-10`}
                  />
                  <button
                    type="button"
                    onClick={() => setShowConfirmPassword(!showConfirmPassword)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-muted hover:text-foreground transition-colors"
                  >
                    {showConfirmPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                  </button>
                </div>
                {(password.length > 0 || confirmPassword.length > 0) && (
                  <div className="grid grid-cols-2 gap-x-3 gap-y-1 mt-2.5">
                    {passwordChecks.map((check) => (
                      <div key={check.label} className={`text-[11px] flex items-center gap-1.5 ${check.met ? "text-emerald-600" : "text-muted/60"}`}>
                        <div className={`w-1.5 h-1.5 rounded-full shrink-0 ${check.met ? "bg-emerald-600" : "bg-muted/30"}`} />
                        {check.label}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <label className="flex items-start gap-2 text-sm text-foreground/60 cursor-pointer pt-1">
                <input
                  type="checkbox"
                  checked={agree}
                  onChange={(e) => setAgree(e.target.checked)}
                  className="w-3.5 h-3.5 accent-accent rounded mt-0.5"
                />
                <span>I agree to the <a href={`${SITE_URL}/terms`} target="_blank" rel="noopener noreferrer" className="text-foreground font-medium hover:underline">Terms</a> and <a href={`${SITE_URL}/privacy`} target="_blank" rel="noopener noreferrer" className="text-foreground font-medium hover:underline">Privacy Policy</a></span>
              </label>

              <button
                type="submit"
                disabled={loading}
                className="w-full bg-accent text-white py-2.5 rounded-lg text-sm font-medium hover:bg-accent/90 transition-all disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 mt-2"
              >
                {loading ? (
                  <>
                    <Loader2 size={16} className="animate-spin" />
                    Creating account...
                  </>
                ) : (
                  <>
                    Create Account
                    <ArrowRight size={16} />
                  </>
                )}
              </button>
            </form>

          <p className="text-sm text-muted text-center mt-8">
            Already have an account?{" "}
            <Link href="/login" className="text-foreground font-medium hover:underline">
              Sign in
            </Link>
          </p>
          </>
          )}
        </div>
      </div>
    </div>
  );
}
