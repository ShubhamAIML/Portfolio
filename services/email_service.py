"""Email service with validation, HTML escaping, Render-safe HTTPS delivery, and SMTP timeout safety."""

from __future__ import annotations

import html
import json
import logging
import smtplib
import socket
import time
from typing import Iterable, List, Tuple

import requests  # pyrefly: ignore[untyped-import]
from flask import current_app
from flask_mail import Message, sanitize_address, sanitize_addresses

logger = logging.getLogger(__name__)

PLACEHOLDER_EMAILS = {"", "your-gmail@gmail.com", "example@gmail.com"}
PLACEHOLDER_PASSWORDS = {"", "your-gmail-app-password"}
RESEND_API_URL = "https://api.resend.com/emails"


class EmailService:
    """Safely sends notification and confirmation emails via HTTPS Webhook/API or timeout-safe SMTP."""

    @staticmethod
    def _sender_name() -> str:
        try:
            prof_svc = current_app.extensions.get("profile_service")
            if prof_svc is not None:
                cached = prof_svc.get_cached_only()
                if cached and cached.get("full_name"):
                    return str(cached["full_name"]).strip()
        except Exception:
            pass
        return "ShubCodeX"

    @staticmethod
    def _clean_credentials() -> tuple[str, str]:
        user = str(current_app.config.get("MAIL_USERNAME") or "").strip()
        pw = str(current_app.config.get("MAIL_PASSWORD") or "").strip()
        if "gmail.com" in str(current_app.config.get("MAIL_SERVER", "")).lower():
            compact = pw.replace(" ", "")
            if len(compact) == 16 and " " in pw:
                pw = compact
                current_app.config["MAIL_PASSWORD"] = pw

        mail = current_app.extensions.get("mail")
        if mail is not None and getattr(mail, "state", None) is not None:
            mail.state.username = user
            mail.state.password = pw
            if user:
                mail.state.default_sender = (EmailService._sender_name(), user)
        return user, pw

    @staticmethod
    def _is_mail_mocked() -> bool:
        mail = current_app.extensions.get("mail")
        return bool(mail is not None and getattr(mail, "__dict__", {}).get("send"))

    @classmethod
    def _transport_mode(cls) -> str:
        if cls._is_mail_mocked() or current_app.config.get("MAIL_SUPPRESS_SEND") or current_app.config.get("TESTING"):
            return "flask_mail"
        if str(current_app.config.get("EMAIL_WEBHOOK_URL") or "").strip():
            return "webhook"
        if str(current_app.config.get("RESEND_API_KEY") or "").strip():
            return "resend"
        return "smtp"

    @classmethod
    def is_configured(cls) -> Tuple[bool, str]:
        webhook_url = str(current_app.config.get("EMAIL_WEBHOOK_URL") or "").strip()
        if webhook_url:
            return True, "Configured via HTTPS Email Webhook (Render Free Tier ready)"

        resend_key = str(current_app.config.get("RESEND_API_KEY") or "").strip()
        if resend_key:
            return True, "Configured via Resend HTTPS API (Render Free Tier ready)"

        user, pw = cls._clean_credentials()
        if not user or user.lower() in PLACEHOLDER_EMAILS:
            return False, "MAIL_USER is not configured (set your Gmail address in .env)."
        if not pw or pw in PLACEHOLDER_PASSWORDS:
            return False, "MAIL_PASS is not configured (set your 16-character Gmail App Password in .env)."
        return True, f"Configured via SMTP ({user})"

    @classmethod
    def _prepare_message(cls, msg: Message) -> None:
        user, _ = cls._clean_credentials()
        if not msg.sender:
            sender_addr = user or str(current_app.config.get("ADMIN_EMAIL") or "noreply@shubcodex.dev").strip()
            msg.sender = (cls._sender_name(), sender_addr)
        msg.charset = "utf-8"
        if msg.date is None:
            msg.date = time.time()

    @classmethod
    def _send_via_webhook(cls, messages: Iterable[Message]) -> None:
        webhook_url = str(current_app.config.get("EMAIL_WEBHOOK_URL") or "").strip()
        secret = str(current_app.config.get("EMAIL_WEBHOOK_SECRET") or "").strip()
        timeout = max(4, int(current_app.config.get("MAIL_TIMEOUT", 8) or 8))

        for msg in messages:
            cls._prepare_message(msg)
            payload = {
                "secret": secret,
                "to": list(msg.recipients or []),
                "subject": str(msg.subject or ""),
                "body": str(msg.body or ""),
                "html": str(msg.html or ""),
                "reply_to": str(msg.reply_to or ""),
                "sender_name": cls._sender_name(),
            }
            resp = requests.post(
                webhook_url,
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json; charset=utf-8"},
                timeout=timeout + 4,
            )
            if resp.status_code >= 400:
                raise RuntimeError(f"Email webhook returned HTTP {resp.status_code}: {resp.text[:200]}")

    @classmethod
    def _send_via_resend(cls, messages: Iterable[Message]) -> None:
        api_key = str(current_app.config.get("RESEND_API_KEY") or "").strip()
        user, _ = cls._clean_credentials()
        from_addr = str(current_app.config.get("RESEND_FROM_EMAIL") or "").strip()
        if not from_addr:
            from_addr = f"{cls._sender_name()} <onboarding@resend.dev>"
        timeout = max(4, int(current_app.config.get("MAIL_TIMEOUT", 8) or 8))

        for msg in messages:
            cls._prepare_message(msg)
            payload = {
                "from": from_addr,
                "to": list(msg.recipients or []),
                "subject": str(msg.subject or ""),
            }
            if msg.html:
                payload["html"] = str(msg.html)
            if msg.body:
                payload["text"] = str(msg.body)
            reply_to = msg.reply_to or user
            if reply_to:
                payload["reply_to"] = str(reply_to)

            resp = requests.post(
                RESEND_API_URL,
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json; charset=utf-8",
                },
                data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                timeout=timeout + 4,
            )
            if resp.status_code >= 400:
                err_msg = resp.text[:200]
                try:
                    err_json = resp.json()
                    if isinstance(err_json, dict) and err_json.get("message"):
                        err_msg = str(err_json["message"])
                except ValueError:
                    pass
                raise RuntimeError(f"Resend API error ({resp.status_code}): {err_msg}")

    @classmethod
    def _send_via_smtp_batch(cls, messages: List[Message]) -> None:
        server = str(current_app.config.get("MAIL_SERVER") or "smtp.gmail.com").strip()
        port = int(current_app.config.get("MAIL_PORT", 587) or 587)
        use_tls = bool(current_app.config.get("MAIL_USE_TLS", True))
        use_ssl = bool(current_app.config.get("MAIL_USE_SSL", False)) or port == 465
        timeout = max(3, int(current_app.config.get("MAIL_TIMEOUT", 8) or 8))
        user, pw = cls._clean_credentials()

        smtp_cls = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
        with smtp_cls(server, port, timeout=timeout) as host:
            host.ehlo()
            if use_tls and not use_ssl:
                host.starttls()
                host.ehlo()
            if user and pw:
                host.login(user, pw)
            for msg in messages:
                cls._prepare_message(msg)
                if msg.has_bad_headers():
                    raise ValueError("Invalid email headers.")
                envelope_from = sanitize_address(msg.sender)
                recipients = list(sanitize_addresses(msg.send_to))
                if recipients:
                    host.sendmail(envelope_from, recipients, msg.as_bytes())

    @classmethod
    def _send_batch(cls, messages: List[Message]) -> None:
        if not messages:
            return
        mode = cls._transport_mode()
        if mode == "flask_mail":
            mail = current_app.extensions.get("mail")
            if not mail:
                raise RuntimeError("Mail extension is not initialized.")
            for msg in messages:
                cls._prepare_message(msg)
                mail.send(msg)
            return

        if mode == "webhook":
            cls._send_via_webhook(messages)
            return

        if mode == "resend":
            cls._send_via_resend(messages)
            return

        cls._send_via_smtp_batch(messages)

    @staticmethod
    def _format_smtp_error(exc: Exception) -> str:
        if isinstance(exc, smtplib.SMTPAuthenticationError):
            return "Gmail SMTP authentication failed. Check MAIL_USER and use a 16-character Gmail App Password in MAIL_PASS."
        if isinstance(exc, (TimeoutError, socket.timeout, OSError, smtplib.SMTPConnectError)):
            return (
                f"Email connection timed out/blocked ({exc}). "
                "Note: Render Free Tier blocks outbound SMTP ports 25/465/587 - set EMAIL_WEBHOOK_URL or RESEND_API_KEY for HTTPS delivery."
            )
        return str(exc)

    @classmethod
    def send_single_email(
        cls,
        subject: str,
        recipients: List[str],
        body: str = "",
        html_body: str = "",
        reply_to: str | None = None,
    ) -> Tuple[bool, str]:
        """Send a single email safely using the configured transport."""
        configured, reason = cls.is_configured()
        is_suppressed = bool(current_app.config.get("MAIL_SUPPRESS_SEND")) or bool(current_app.config.get("TESTING"))
        if not configured and not is_suppressed:
            return False, reason

        msg = Message(
            subject=subject,
            recipients=recipients,
            body=body or None,
            html=html_body or None,
            reply_to=reply_to,
            charset="utf-8",
        )
        try:
            cls._send_batch([msg])
            return True, "Email sent."
        except Exception as exc:
            err = cls._format_smtp_error(exc)
            logger.error("Email send failed: %s", err)
            return False, err

    @classmethod
    def send_contact_notifications(
        cls,
        name: str,
        email: str,
        service: str,
        mobile: str,
        message: str,
        city: str = "-",
        country: str = "-",
    ) -> Tuple[bool, str]:
        """Send admin notification and user confirmation email. Returns (sent_ok, error_or_status)."""
        configured, reason = cls.is_configured()
        is_suppressed = bool(current_app.config.get("MAIL_SUPPRESS_SEND")) or bool(current_app.config.get("TESTING"))
        if not configured and not is_suppressed:
            logger.warning("Email skipped: %s", reason)
            return False, reason

        user, _ = cls._clean_credentials()
        admin_recipient = user or str(current_app.config.get("ADMIN_EMAIL") or "").strip()
        sender_name = cls._sender_name()

        clean_name = " ".join((name or "").split())
        clean_email = (email or "").strip()
        clean_service = " ".join((service or "").split()) or "General Inquiry"
        clean_mobile = " ".join((mobile or "").split()) or "Not Provided"
        clean_message = (message or "").strip()
        location_text = ", ".join(part for part in ((city or "").strip(), (country or "").strip()) if part and part != "-") or "Not Available"

        safe_sender = html.escape(sender_name)
        safe_name = html.escape(clean_name)
        safe_service = html.escape(clean_service)
        safe_email = html.escape(clean_email)
        safe_mobile = html.escape(clean_mobile)
        safe_location = html.escape(location_text)
        safe_message_html = html.escape(clean_message).replace("\n", "<br>")

        messages: List[Message] = []
        if admin_recipient:
            admin_plain = (
                f"New Portfolio Inquiry - {sender_name}\n\n"
                f"Name: {clean_name}\n"
                f"Email: {clean_email}\n"
                f"Mobile: {clean_mobile}\n"
                f"Service: {clean_service}\n"
                f"Location: {location_text}\n\n"
                f"Message:\n{clean_message}\n\n"
                "Reply directly to this email to respond to the sender.\n"
            )
            admin_html = f"""
<!DOCTYPE html>
<html>
  <body style="margin:0; padding:24px; background-color:#f4f6fb; font-family:Arial, Helvetica, sans-serif; color:#1e293b;">
    <div style="max-width:600px; margin:0 auto; background:#ffffff; border-radius:12px; border:1px solid #e2e8f0; overflow:hidden;">
      <div style="background:#1e293b; padding:20px 24px; color:#ffffff;">
        <div style="font-size:12px; text-transform:uppercase; letter-spacing:1px; color:#93c5fd; font-weight:bold;">{safe_sender} Portfolio</div>
        <h2 style="margin:6px 0 0; font-size:20px; font-weight:700;">New Service Inquiry Received</h2>
      </div>
      <div style="padding:24px;">
        <table cellpadding="8" cellspacing="0" style="width:100%; border-collapse:collapse; font-size:14px;">
          <tr><td style="width:120px; color:#64748b; font-weight:bold; border-bottom:1px solid #f1f5f9;">Name</td><td style="color:#0f172a; border-bottom:1px solid #f1f5f9;">{safe_name}</td></tr>
          <tr><td style="color:#64748b; font-weight:bold; border-bottom:1px solid #f1f5f9;">Email</td><td style="color:#0f172a; border-bottom:1px solid #f1f5f9;"><a href="mailto:{safe_email}" style="color:#2563eb; text-decoration:none;">{safe_email}</a></td></tr>
          <tr><td style="color:#64748b; font-weight:bold; border-bottom:1px solid #f1f5f9;">Mobile</td><td style="color:#0f172a; border-bottom:1px solid #f1f5f9;">{safe_mobile}</td></tr>
          <tr><td style="color:#64748b; font-weight:bold; border-bottom:1px solid #f1f5f9;">Service</td><td style="color:#0f172a; border-bottom:1px solid #f1f5f9;"><strong>{safe_service}</strong></td></tr>
          <tr><td style="color:#64748b; font-weight:bold; border-bottom:1px solid #f1f5f9;">Location</td><td style="color:#0f172a; border-bottom:1px solid #f1f5f9;">{safe_location}</td></tr>
        </table>
        <div style="margin-top:18px; padding:16px; background:#f8fafc; border-left:4px solid #4a6cf7; border-radius:6px;">
          <div style="font-size:12px; font-weight:bold; text-transform:uppercase; color:#475569; margin-bottom:6px;">Message</div>
          <div style="font-size:14px; line-height:1.6; color:#0f172a;">{safe_message_html}</div>
        </div>
        <p style="margin:18px 0 0; font-size:12px; color:#64748b;">Tip: Click Reply in your inbox to respond directly to {safe_name}.</p>
      </div>
    </div>
  </body>
</html>
"""
            messages.append(
                Message(
                    subject=f"New Inquiry: {clean_service} - {clean_name}",
                    recipients=[admin_recipient],
                    body=admin_plain,
                    html=admin_html,
                    reply_to=clean_email or None,
                    charset="utf-8",
                )
            )

        if clean_email:
            user_plain = (
                f"Hi {clean_name},\n\n"
                f"Thank you for reaching out through my portfolio website.\n"
                f"I have received your inquiry and will get back to you shortly.\n\n"
                f"Summary of your inquiry:\n"
                f"- Service: {clean_service}\n"
                f"- Email: {clean_email}\n"
                f"- Mobile: {clean_mobile}\n"
                f"- Message: {clean_message}\n\n"
                f"Best regards,\n{sender_name}\n"
            )
            user_html = f"""
<!DOCTYPE html>
<html>
  <body style="margin:0; padding:24px; background-color:#f4f6fb; font-family:Arial, Helvetica, sans-serif; color:#1e293b;">
    <div style="max-width:600px; margin:0 auto; background:#ffffff; border-radius:12px; border:1px solid #e2e8f0; overflow:hidden;">
      <div style="background:#4a6cf7; padding:22px 24px; color:#ffffff;">
        <div style="font-size:12px; text-transform:uppercase; letter-spacing:1px; color:#dbeafe; font-weight:bold;">Confirmation</div>
        <h2 style="margin:6px 0 0; font-size:20px; font-weight:700;">Thank You for Getting in Touch</h2>
      </div>
      <div style="padding:24px; font-size:14px; line-height:1.65; color:#334155;">
        <p style="margin:0 0 12px;">Hi <strong style="color:#0f172a;">{safe_name}</strong>,</p>
        <p style="margin:0 0 16px;">Thank you for reaching out through my portfolio website. I have received your message and will get back to you as soon as possible.</p>
        <div style="background:#f8fafc; border:1px solid #e2e8f0; border-radius:8px; padding:14px 16px; margin-bottom:18px;">
          <div style="font-size:12px; font-weight:bold; text-transform:uppercase; color:#4a6cf7; margin-bottom:8px;">Submitted Details</div>
          <table cellpadding="6" cellspacing="0" style="width:100%; border-collapse:collapse; font-size:13.5px;">
            <tr><td style="width:110px; color:#64748b; font-weight:bold;">Service:</td><td style="color:#0f172a;">{safe_service}</td></tr>
            <tr><td style="color:#64748b; font-weight:bold;">Email:</td><td style="color:#0f172a;">{safe_email}</td></tr>
            <tr><td style="color:#64748b; font-weight:bold;">Mobile:</td><td style="color:#0f172a;">{safe_mobile}</td></tr>
            <tr><td style="color:#64748b; font-weight:bold; vertical-align:top;">Message:</td><td style="color:#0f172a;">{safe_message_html}</td></tr>
          </table>
        </div>
        <p style="margin:0;">Best regards,<br><strong style="color:#0f172a;">{safe_sender}</strong></p>
      </div>
    </div>
  </body>
</html>
"""
            messages.append(
                Message(
                    subject=f"Inquiry Received - {sender_name}",
                    recipients=[clean_email],
                    body=user_plain,
                    html=user_html,
                    reply_to=admin_recipient or None,
                    charset="utf-8",
                )
            )

        try:
            cls._send_batch(messages)
            return True, "Emails sent."
        except Exception as exc:
            err = cls._format_smtp_error(exc)
            logger.error("Email send failed: %s", err)
            return False, err

    @classmethod
    def send_test_email(cls, recipient: str = "") -> Tuple[bool, str]:
        """Verify live email connection and send a test email."""
        configured, reason = cls.is_configured()
        if not configured:
            return False, reason

        user, _ = cls._clean_credentials()
        target = (recipient or user or str(current_app.config.get("ADMIN_EMAIL") or "")).strip()
        if not target:
            return False, "Please provide a recipient email address."
        sender_name = cls._sender_name()
        try:
            msg = Message(
                subject=f"Test Email - {sender_name} Portfolio CMS",
                recipients=[target],
                body=f"Your {sender_name} Portfolio email configuration is working properly.",
                charset="utf-8",
            )
            cls._send_batch([msg])
            return True, f"Test email sent successfully to {target}."
        except smtplib.SMTPAuthenticationError:
            return (
                False,
                "Gmail SMTP authentication failed. Make sure 2-Step Verification is ON and MAIL_PASS is a 16-character Gmail App Password.",
            )
        except Exception as exc:
            return False, f"Failed to send test email: {cls._format_smtp_error(exc)}"
