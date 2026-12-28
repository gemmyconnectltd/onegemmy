import asyncio
import html
import re
import smtplib
import uuid
from email import encoders
from email.mime.base import MIMEBase
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formatdate

from app.core.config import settings
from app.core.logging import get_logger

log = get_logger("email")

class EmailDeliveryError(Exception):
    """Safe transport outcome; an uncertain SMTP DATA result must not be auto-retried."""

    def __init__(self, *, retryable: bool = False, uncertain: bool = False, rejected: bool = False,
                 smtp_code: int | None = None, detail: str | None = None):
        self.retryable = retryable
        self.uncertain = uncertain
        self.rejected = rejected  # the server permanently refused the recipient (5xx) — a hard bounce
        self.smtp_code = smtp_code  # the mail server's reply code and words, kept for the admin "Email problems" list
        self.detail = detail
        super().__init__("SMTP acceptance is uncertain; check Sent Items before retrying." if uncertain
                         else "The mail server did not accept the message.")


LOGO_URL = "https://pesaa.io/icons/icon-192x192.png"


def _message_id(from_header: str) -> str:
    """Unique, RFC 5322 Message-ID with the From domain — some spam filters
    downgrade mail whose Message-ID lacks a plausible domain."""
    match = re.search(r"<([^>]+)>", from_header)
    domain = match.group(1).rsplit("@", 1)[-1] if match and "@" in match.group(1) else "localhost"
    return f"<{uuid.uuid4()}@{domain}>"


def _resolve_smtp_credentials(sender: str) -> tuple[str, str, str]:
    """Resolves (user, password, From header) for a `sender` category
    ("accounts" or "admin" — see send_email). Each category falls back to
    the legacy single-mailbox SMTP_USER/SMTP_PASSWORD/EMAIL_FROM settings
    when its own isn't configured, so a deployment that hasn't set the new
    per-category env vars yet keeps sending exactly as it did before."""
    if sender == "marketing":
        return (
            settings.MARKETING_SMTP_USER or settings.SMTP_USER,
            settings.MARKETING_SMTP_PASSWORD or settings.SMTP_PASSWORD,
            settings.MARKETING_EMAIL_FROM or settings.EMAIL_FROM,
        )
    if sender == "support":
        return (
            settings.SUPPORT_SMTP_USER or settings.SMTP_USER,
            settings.SUPPORT_SMTP_PASSWORD or settings.SMTP_PASSWORD,
            settings.SUPPORT_EMAIL_FROM or settings.EMAIL_FROM,
        )
    if sender == "admin":
        return (
            settings.ADMIN_SMTP_USER or settings.SMTP_USER,
            settings.ADMIN_SMTP_PASSWORD or settings.SMTP_PASSWORD,
            settings.ADMIN_EMAIL_FROM or settings.EMAIL_FROM,
        )
    return (
        settings.ACCOUNTS_SMTP_USER or settings.SMTP_USER,
        settings.ACCOUNTS_SMTP_PASSWORD or settings.SMTP_PASSWORD,
        settings.ACCOUNTS_EMAIL_FROM or settings.EMAIL_FROM,
    )


def _plain_text(html_body: str) -> str:
    """Rough plaintext rendition of a template — sent alongside the HTML so the
    message is never HTML-only (a strong spam signal)."""
    text = html_body.replace("<br>", "\n").replace("</p>", "\n")
    text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(re.sub(r"[ \t]{2,}", " ", text)).strip()


def _preheader(text: str) -> str:
    """Hidden preview text shown next to the subject line in most inbox lists."""
    return (
        f'<div style="display:none;max-height:0;max-width:0;opacity:0;overflow:hidden;'
        f'mso-hide:all;">{html.escape(text)}</div>'
    )


def _branded_html(title: str, body: str, preheader: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="color-scheme" content="light" />
</head>
<body style="margin:0;padding:0;background:#f0efec;font-family:-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
  {_preheader(preheader) if preheader else ""}
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f0efec;padding:40px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="540" cellpadding="0" cellspacing="0" style="max-width:540px;width:100%;background:#ffffff;border-radius:16px;overflow:hidden;border:1px solid #e8e4df;box-shadow:0 1px 3px rgba(20,16,10,0.04);">
          <tr>
            <td style="background:linear-gradient(135deg,#16a34a 0%,#166534 100%);padding:28px 32px;">
              <table role="presentation" cellpadding="0" cellspacing="0">
                <tr>
                  <td style="padding-right:10px;">
                    <img src="{LOGO_URL}" width="30" height="30" alt="" style="display:block;border-radius:7px;" />
                  </td>
                  <td>
                    <span style="color:#ffffff;font-size:19px;font-weight:700;letter-spacing:-0.01em;">Pesaa</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding:36px 32px 32px;">
              <h1 style="margin:0 0 14px;font-size:21px;font-weight:700;color:#1c1b18;letter-spacing:-0.01em;line-height:1.3;">{title}</h1>
              <div style="font-size:14.5px;line-height:1.65;color:#4a463f;">{body}</div>
            </td>
          </tr>
          <tr>
            <td style="padding:20px 32px;border-top:1px solid #eeeae5;background:#faf9f7;">
              <p style="margin:0 0 4px;font-size:12.5px;color:#8a857c;line-height:1.6;">
                <strong style="color:#6a655c;">Pesaa</strong> &middot; Kigali, Rwanda
              </p>
              <p style="margin:0;font-size:11.5px;color:#a8a39a;line-height:1.6;">
                This is a transactional email sent because of activity on your Pesaa account. If you have questions, just reply to this email.
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""


def _button_html(url: str, label: str) -> str:
    safe_url = html.escape(url, quote=True)
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" style="margin:24px 0 4px;">'
        f'<tr><td style="border-radius:10px;background:#16a34a;">'
        f'<a href="{safe_url}" style="display:inline-block;padding:13px 26px;font-size:14px;font-weight:600;'
        f'color:#ffffff;text-decoration:none;border-radius:10px;">{html.escape(label)}</a>'
        f"</td></tr></table>"
        f'<p style="margin:10px 0 0;font-size:12px;color:#a8a39a;word-break:break-all;">'
        f'Or copy this link: <span style="color:#8a857c;">{safe_url}</span></p>'
    )


def _security_note(text: str) -> str:
    return (
        f'<table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="margin-top:22px;">'
        f'<tr><td style="background:#fdf6ec;border:1px solid #f0dfc2;border-radius:10px;padding:12px 16px;">'
        f'<p style="margin:0;font-size:12.5px;color:#8a6a2e;line-height:1.55;">{text}</p>'
        f"</td></tr></table>"
    )


async def send_email_message(
    to: str, subject: str, html_body: str, text_body: str | None = None, reply_to: str | None = None,
    sender: str = "accounts", headers: dict[str, str] | None = None,
    attachments: list[tuple[str, str, bytes]] | None = None,
    *, message_id: str | None = None, from_header: str | None = None,
    raise_errors: bool = False, kind: str | None = None,
) -> str | None:
    """Send an email via SMTP and return its Message-ID (None when it could not be sent) — the id is what lets a
    customer's reply be threaded back onto the conversation. `headers` adds extra headers (In-Reply-To,
    References); `attachments` is a list of (filename, mimetype, bytes). Fails soft. See send_email."""
    user, password, configured_from = _resolve_smtp_credentials(sender)
    from_header = from_header or configured_from
    if not user or not password:
        log.warning("email.disabled", extra={"_extra_fields": {"sender": sender}})
        if raise_errors:
            raise EmailDeliveryError()
        return None

    body = MIMEMultipart("alternative")
    body.attach(MIMEText(text_body or _plain_text(html_body), "plain"))
    body.attach(MIMEText(html_body, "html"))
    if attachments:
        msg = MIMEMultipart("mixed")
        msg.attach(body)
        for filename, mimetype, data in attachments:
            maintype, _, subtype = (mimetype or "application/octet-stream").partition("/")
            part = MIMEBase(maintype or "application", subtype or "octet-stream")
            part.set_payload(data)
            encoders.encode_base64(part)
            part.add_header("Content-Disposition", "attachment", filename=filename)
            msg.attach(part)
    else:
        msg = body
    msg["Subject"] = subject
    msg["From"] = from_header
    msg["To"] = to
    msg["Date"] = formatdate(localtime=True)
    message_id = message_id or _message_id(from_header)
    msg["Message-ID"] = message_id
    msg["MIME-Version"] = "1.0"
    if reply_to:
        msg["Reply-To"] = reply_to
    for key, value in (headers or {}).items():
        if key.lower() not in {"message-id", "from", "to", "subject"}:
            msg[key] = value

    def _deliver() -> None:
        data_started = False
        try:
            with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
                server.ehlo()
                server.starttls()
                server.ehlo()
                server.login(user, password)
                data_started = True
                refused = server.send_message(msg)
                if isinstance(refused, dict) and refused:  # smtplib returns {} when every recipient was accepted
                    raise smtplib.SMTPRecipientsRefused(refused)
        except smtplib.SMTPRecipientsRefused as error:
            codes = [value[0] for value in error.recipients.values()]
            first = next(iter(error.recipients.values()), (None, b""))
            raise EmailDeliveryError(retryable=bool(codes) and all(400 <= code < 500 for code in codes),
                                     rejected=bool(codes) and all(500 <= code < 600 for code in codes),
                                     smtp_code=first[0], detail=_server_words(first[1])) from None
        except smtplib.SMTPResponseException as error:
            raise EmailDeliveryError(retryable=400 <= error.smtp_code < 500, smtp_code=error.smtp_code,
                                     detail=_server_words(error.smtp_error)) from None
        except (OSError, smtplib.SMTPServerDisconnected):
            raise EmailDeliveryError(retryable=not data_started, uncertain=data_started) from None
        except smtplib.SMTPException:
            raise EmailDeliveryError() from None

    try:
        # smtplib blocks: run it off the event loop so a slow mail server never stalls other requests.
        await asyncio.to_thread(_deliver)
        log.info("email.sent", extra={"_extra_fields": {"sender": sender}})
        return message_id
    except Exception as error:
        log.warning("email.send_error", extra={"_extra_fields": {"sender": sender}})
        if not raise_errors and sender != "marketing":  # marketing and callers that handle errors keep their own records
            await _note_problem(to, subject, kind, error)
        if raise_errors:
            if isinstance(error, EmailDeliveryError):
                raise
            raise EmailDeliveryError(uncertain=True) from None
        return None


async def _note_problem(to: str, subject: str, kind: str | None, error: Exception) -> None:
    """Puts a mail that could not be sent on the admin "Email problems" list. Never raises: email must not break a request."""
    try:
        from app.modules.admin import email_problems

        await email_problems.record_send_failure(to=to, subject=subject, kind=kind, error=error)
    except Exception:  # noqa: BLE001 - recording a failure must never fail the caller
        log.warning("email.problem_not_recorded")


def _server_words(raw: bytes | str | None) -> str | None:
    text = raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw
    return re.sub(r"\s+", " ", text).strip()[:500] if text else None


async def send_email(
    to: str, subject: str, html_body: str, text_body: str | None = None, reply_to: str | None = None,
    sender: str = "accounts", kind: str | None = None,
) -> bool:
    """Send an email via SMTP, from the mailbox configured for `sender`:
    "accounts" (default) for account-lifecycle mail (welcome, verification,
    password reset, invites), "admin" for tenant-approval/admin-review
    mail, or "support" for customer-support replies — see
    _resolve_smtp_credentials. Fails soft — email must never break a
    request. Never logs the password, only to/subject/sender."""
    return await send_email_message(to, subject, html_body, text_body, reply_to, sender, kind=kind) is not None


def _welcome_body(full_name: str, tenant_name: str, tenant_slug: str, dashboard_url: str) -> str:
    name = html.escape(full_name or "there")
    return (
        f"<p style='margin:0 0 14px;'>Hi {name},</p>"
        f"<p style='margin:0 0 14px;'>Your business account <strong>{html.escape(tenant_name)}</strong> is ready on Pesaa. "
        f"You can now record sales, manage inventory, track expenses, and run your shop from anywhere.</p>"
        f"<table role='presentation' cellpadding='0' cellspacing='0' width='100%' style='margin:18px 0;'>"
        f"<tr><td style='background:#faf9f7;border:1px solid #eeeae5;border-radius:10px;padding:12px 16px;'>"
        f"<p style='margin:0;font-size:12px;color:#a8a39a;text-transform:uppercase;letter-spacing:0.04em;'>Your business link</p>"
        f"<p style='margin:2px 0 0;font-size:14px;font-weight:600;color:#1c1b18;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;'>{html.escape(tenant_slug)}</p>"
        f"</td></tr></table>"
        + _button_html(dashboard_url, "Open your dashboard")
        + _security_note(
            "For your security, never share your Pesaa password with anyone — our team will never ask for it. "
            "If you didn't create this account, reply to this email and let us know."
        )
    )


async def send_welcome_email(
    to: str,
    full_name: str,
    tenant_name: str,
    tenant_slug: str,
    dashboard_url: str | None = None,
    sender: str = "accounts",
) -> bool:
    subject = "Welcome to Pesaa — your account is ready"
    body = _welcome_body(full_name, tenant_name, tenant_slug, dashboard_url or f"{settings.FRONTEND_URL}/login")
    preheader = f"{tenant_name} is set up on Pesaa. Open your dashboard to get started."
    return await send_email(to, subject, _branded_html("Welcome to Pesaa 🎉", body, preheader), text_body=None, sender=sender, kind="welcome")


def _registration_received_body(full_name: str, tenant_name: str) -> str:
    name = html.escape(full_name or "there")
    return (
        f"<p style='margin:0 0 14px;'>Hi {name},</p>"
        f"<p style='margin:0 0 14px;'>Thanks for registering <strong>{html.escape(tenant_name)}</strong> on Pesaa. "
        "Your account is now waiting for a quick review by our team.</p>"
        "<p style='margin:0;'>Once approved, we'll email you and you can sign in with the password you already "
        "chose — no action is needed from you in the meantime.</p>"
    )


async def send_registration_received_email(to: str, full_name: str, tenant_name: str, sender: str = "accounts") -> bool:
    subject = "We've received your Pesaa registration"
    body = _registration_received_body(full_name, tenant_name)
    preheader = f"{tenant_name} is pending a quick review before you can sign in."
    return await send_email(to, subject, _branded_html("Registration received", body, preheader), text_body=None, sender=sender, kind="registration_received")


def _reset_body(full_name: str, reset_link: str) -> str:
    name = html.escape(full_name or "there")
    return (
        f"<p style='margin:0 0 14px;'>Hi {name},</p>"
        f"<p style='margin:0 0 4px;'>We received a request to reset the password on your Pesaa account.</p>"
        f"<p style='margin:0;'>This link expires in 30 minutes and can only be used once.</p>"
        + _button_html(reset_link, "Reset your password")
        + _security_note(
            "Didn't request this? Your password is still safe — you can ignore this email and no changes will be made. "
            "If this keeps happening, reply to this email so we can help secure your account."
        )
    )


async def send_password_reset_email(
    to: str,
    full_name: str,
    reset_link: str,
    sender: str = "accounts",
) -> bool:
    subject = "Reset your Pesaa password"
    body = _reset_body(full_name, reset_link)
    preheader = "This password reset link expires in 30 minutes."
    return await send_email(to, subject, _branded_html("Reset your password", body, preheader), text_body=None, sender=sender, kind="password_reset")


async def send_notice_email(to: str, subject: str, title: str, body_html: str, preheader: str = "", sender: str = "admin") -> bool:
    """A branded one-off notice (suspension, platform announcement). `body_html` must already be escaped."""
    return await send_email(to, subject, _branded_html(title, body_html, preheader), text_body=None, sender=sender, kind="notice")


def _pending_signup_body(
    tenant_name: str, tenant_slug: str, review_url: str, owner_name: str | None = None, owner_email: str | None = None,
    phone: str | None = None, preferred_contact: str | None = None, approval: bool = True,
) -> str:
    def row(label: str, value: str) -> str:
        return (f"<p style='margin:10px 0 0;font-size:12px;color:#a8a39a;text-transform:uppercase;letter-spacing:0.04em;'>{label}</p>"
                f"<p style='margin:2px 0 0;font-size:14px;color:#1c1b18;'>{value}</p>")

    rows = ""
    if owner_name or owner_email:
        rows += row("Owner", html.escape(" · ".join(x for x in (owner_name, owner_email) if x)))
    if phone:
        rows += row("Phone", html.escape(phone))
    if preferred_contact:
        way = {
            "all": "WhatsApp, phone call and email",
            "email": f"Email ({html.escape(owner_email or '')})",
            "phone": f"Phone call ({html.escape(phone or '')})",
            "whatsapp": f"WhatsApp ({html.escape(phone or '')})",
        }.get(preferred_contact, html.escape(preferred_contact))
        rows += row("Prefers to be contacted by", f"<strong>{way}</strong>")
    return (
        ("<p style='margin:0 0 14px;'>A new business just registered on Pesaa and is waiting for approval.</p>" if approval else
         "<p style='margin:0 0 14px;'>A new business just signed up on Pesaa. Its account is active and the owner is choosing a plan.</p>")
        +         "<table role='presentation' cellpadding='0' cellspacing='0' width='100%' style='margin:18px 0;'>"
        "<tr><td style='background:#faf9f7;border:1px solid #eeeae5;border-radius:10px;padding:12px 16px;'>"
        "<p style='margin:0;font-size:12px;color:#a8a39a;text-transform:uppercase;letter-spacing:0.04em;'>Business</p>"
        f"<p style='margin:2px 0 0;font-size:14px;font-weight:600;color:#1c1b18;'>{html.escape(tenant_name)} "
        f"<span style='color:#a8a39a;font-weight:400;'>({html.escape(tenant_slug)})</span></p>"
        f"{rows}"
        "</td></tr></table>"
        + _button_html(review_url, "Review in admin portal" if approval else "Open in admin portal")
    )


async def send_pending_signup_email(
    to: str, tenant_name: str, tenant_slug: str, review_url: str, sender: str = "admin", owner_name: str | None = None,
    owner_email: str | None = None, phone: str | None = None, preferred_contact: str | None = None, approval: bool = True,
) -> bool:
    """Tells a platform admin about a new signup: one awaiting approval, or (approval=False) one that is already active."""
    title = "New signup pending approval" if approval else "New business signed up"
    subject = f"{title}: {tenant_name}"
    body = _pending_signup_body(tenant_name, tenant_slug, review_url, owner_name, owner_email, phone, preferred_contact, approval)
    preheader = f"{tenant_name} is waiting for approval." if approval else f"{tenant_name} just joined Pesaa."
    return await send_email(to, subject, _branded_html(title, body, preheader), text_body=None, sender=sender, kind="pending_signup" if approval else "new_signup")


def _account_approved_body(full_name: str, tenant_name: str, login_email: str, dashboard_url: str) -> str:
    name = html.escape(full_name or "there")
    return (
        f"<p style='margin:0 0 14px;'>Hi {name},</p>"
        f"<p style='margin:0 0 14px;'>Good news — your business account <strong>{html.escape(tenant_name)}</strong> "
        "has been approved and is ready to use. Sign in with the email and password you registered with.</p>"
        f"<table role='presentation' cellpadding='0' cellspacing='0' width='100%' style='margin:18px 0;'>"
        f"<tr><td style='background:#faf9f7;border:1px solid #eeeae5;border-radius:10px;padding:14px 16px;'>"
        f"<p style='margin:0;font-size:12px;color:#a8a39a;text-transform:uppercase;letter-spacing:0.04em;'>Email</p>"
        f"<p style='margin:2px 0 0;font-size:14px;font-weight:600;color:#1c1b18;'>{html.escape(login_email)}</p>"
        f"</td></tr></table>"
        + _button_html(dashboard_url, "Log in now")
    )


async def send_account_approved_email(to: str, full_name: str, tenant_name: str, dashboard_url: str, sender: str = "admin") -> bool:
    subject = "Your Pesaa account is approved"
    body = _account_approved_body(full_name, tenant_name, to, dashboard_url)
    preheader = f"{tenant_name} is approved and ready on Pesaa."
    return await send_email(to, subject, _branded_html("You're approved!", body, preheader), text_body=None, sender=sender, kind="account_approved")


def _invite_body(full_name: str, tenant_name: str, temp_password: str, login_url: str) -> str:
    name = html.escape(full_name or "there")
    return (
        f"<p style='margin:0 0 14px;'>Hi {name},</p>"
        f"<p style='margin:0 0 14px;'>You've been added to <strong>{html.escape(tenant_name)}</strong> on Pesaa. "
        f"Use the temporary password below to sign in for the first time.</p>"
        f"<table role='presentation' cellpadding='0' cellspacing='0' width='100%' style='margin:18px 0;'>"
        f"<tr><td style='background:#faf9f7;border:1px solid #eeeae5;border-radius:10px;padding:14px 16px;'>"
        f"<p style='margin:0;font-size:12px;color:#a8a39a;text-transform:uppercase;letter-spacing:0.04em;'>Temporary password</p>"
        f"<p style='margin:4px 0 0;font-size:17px;font-weight:700;color:#1c1b18;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:0.02em;'>{html.escape(temp_password)}</p>"
        f"</td></tr></table>"
        + _button_html(login_url, "Log in to Pesaa")
        + _security_note(
            "This password is temporary and known to whoever invited you — for your security, "
            "<strong>change it immediately after your first sign-in</strong> (Settings &rarr; Security). "
            "If you didn't expect this invitation, you can safely ignore this email."
        )
    )


async def send_invite_email(
    to: str,
    full_name: str,
    tenant_name: str,
    temp_password: str,
    login_url: str | None = None,
    sender: str = "accounts",
) -> bool:
    subject = f"You've been invited to {tenant_name} on Pesaa"
    body = _invite_body(full_name, tenant_name, temp_password, login_url or f"{settings.FRONTEND_URL}/login")
    preheader = f"Join {tenant_name} on Pesaa — your temporary password is inside."
    return await send_email(to, subject, _branded_html(f"You're invited to {tenant_name} 🎉", body, preheader), text_body=None, sender=sender, kind="invite")


def _temp_password_body(
    full_name: str, tenant_name: str, temp_password: str, login_url: str, reset_by: str | None
) -> str:
    name = html.escape(full_name or "there")
    who = f" by <strong>{html.escape(reset_by)}</strong>" if reset_by else ""
    return (
        f"<p style='margin:0 0 14px;'>Hi {name},</p>"
        f"<p style='margin:0 0 14px;'>An administrator{who} reset your Pesaa password for "
        f"<strong>{html.escape(tenant_name)}</strong>. Use the temporary password below to sign in.</p>"
        f"<table role='presentation' cellpadding='0' cellspacing='0' width='100%' style='margin:18px 0;'>"
        f"<tr><td style='background:#faf9f7;border:1px solid #eeeae5;border-radius:10px;padding:14px 16px;'>"
        f"<p style='margin:0;font-size:12px;color:#a8a39a;text-transform:uppercase;letter-spacing:0.04em;'>Temporary password</p>"
        f"<p style='margin:4px 0 0;font-size:17px;font-weight:700;color:#1c1b18;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;letter-spacing:0.02em;'>{html.escape(temp_password)}</p>"
        f"</td></tr></table>"
        + _button_html(login_url, "Log in to Pesaa")
        + _security_note(
            "This password was set by an administrator and is temporary — "
            "<strong>change it immediately after signing in</strong> (Settings &rarr; Security). "
            "If you weren't expecting this, contact your administrator."
        )
    )


async def send_temp_password_email(
    to: str,
    full_name: str,
    tenant_name: str,
    temp_password: str,
    login_url: str | None = None,
    reset_by: str | None = None,
    sender: str = "accounts",
) -> bool:
    """An admin-issued password reset. Separate from send_invite_email so the
    wording tells the user their password was reset rather than that they
    were newly invited."""
    subject = f"Your {tenant_name} password was reset"
    body = _temp_password_body(
        full_name, tenant_name, temp_password, login_url or f"{settings.FRONTEND_URL}/login", reset_by
    )
    preheader = f"Use this temporary password to sign in to {tenant_name}."
    return await send_email(to, subject, _branded_html("Your password was reset", body, preheader), text_body=None, sender=sender, kind="temp_password")


def _contact_field_row(label: str, value: str) -> str:
    return (
        f"<p style='margin:0 0 4px;font-size:12px;color:#a8a39a;text-transform:uppercase;letter-spacing:0.04em;'>{html.escape(label)}</p>"
        f"<p style='margin:2px 0 14px;font-size:14px;font-weight:600;color:#1c1b18;'>{html.escape(value)}</p>"
    )


def _contact_body(
    name: str,
    email: str,
    company: str,
    phone: str | None,
    industry: str | None,
    employee_count: str | None,
    inquiry_type: str | None,
    message: str,
) -> str:
    safe_message = html.escape(message).replace("\n", "<br>")
    rows = (
        _contact_field_row("From", f"{name} <{email}>")
        + _contact_field_row("Business", company)
        + (_contact_field_row("Phone", phone) if phone else "")
        + (_contact_field_row("Industry", industry) if industry else "")
        + (_contact_field_row("Business size", employee_count) if employee_count else "")
        + (_contact_field_row("Inquiry type", inquiry_type) if inquiry_type else "")
    )
    return (
        rows
        + "<p style='margin:0 0 4px;font-size:12px;color:#a8a39a;text-transform:uppercase;letter-spacing:0.04em;'>Message</p>"
        f"<p style='margin:2px 0 0;'>{safe_message}</p>"
    )


async def send_contact_email(
    name: str,
    email: str,
    company: str,
    phone: str | None,
    industry: str | None,
    employee_count: str | None,
    inquiry_type: str | None,
    message: str,
    sender: str = "accounts",
) -> bool:
    """Relays a marketing-site contact form submission straight to the team
    inbox — no DB write, this is just mail forwarding. `reply-to` is set to
    the visitor's own address so replying goes straight to them."""
    subject = f"New {inquiry_type.lower() if inquiry_type else 'contact form'} inquiry from {company}"
    body = _contact_body(name, email, company, phone, industry, employee_count, inquiry_type, message)
    preheader = message[:120]
    return await send_email(
        to=settings.CONTACT_INBOX,
        subject=subject,
        html_body=_branded_html("New contact form submission", body, preheader),
        text_body=None,
        reply_to=email,
        sender=sender,
    )
