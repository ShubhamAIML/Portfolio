"""Email service with validation, HTML escaping, Render-safe HTTPS delivery, and SMTP timeout safety."""

from __future__ import annotations

import html
import logging
import smtplib
import socket
import time
from typing import Iterable, List, Tuple

import requests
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
            resp = requests.post(webhook_url, json=payload, timeout=timeout + 4)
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
                    "Content-Type": "application/json",
                },
                json=payload,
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
                "Note: Render Free Tier blocks outbound SMTP ports 25/465/587 — set EMAIL_WEBHOOK_URL or RESEND_API_KEY for HTTPS delivery."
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

        messages: List[Message] = []
        if admin_recipient:
            admin_body = (
                "\n📥 New Contact Form Submission:\n\n"
                f"Name: {name}\n"
                f"Email: {email}\n"
                f"Mobile: {mobile or 'Not Provided'}\n"
                f"Service: {service}\n"
                f"Message: {message}\n"
                f"City: {city}\n"
                f"Country: {country}\n"
            )
            messages.append(
                Message(
                    subject="📨 New Contact Request",
                    recipients=[admin_recipient],
                    body=admin_body,
                    reply_to=email or None,
                )
            )

        if email:
            safe_name = html.escape(name)
            safe_service = html.escape(service)
            safe_email = html.escape(email)
            safe_mobile = html.escape(mobile or "Not Provided")
            safe_message = html.escape(message).replace("\n", "<br>")

            html_body = f"""
<html>
  <body style="font-family: Arial, sans-serif; color: #333;">
    <p>Hi {safe_name},</p>
    <p>Thank you for reaching out to me through my portfolio website! 🙌</p>
    <p>I've received your message and will get back to you as soon as possible. In the meantime, feel free to explore more of my work on the site.</p>
    <p><strong>Here are the details you submitted:</strong></p>
    <table cellpadding="8" style="border-collapse: collapse;">
      <tr><td><strong style='color:#4a6cf7;'>Service:</strong></td><td>{safe_service}</td></tr>
      <tr><td><strong style='color:#4a6cf7;'>Email:</strong></td><td>{safe_email}</td></tr>
      <tr><td><strong style='color:#4a6cf7;'>Mobile Number:</strong></td><td>{safe_mobile}</td></tr>
      <tr><td><strong style='color:#4a6cf7;'>Message:</strong></td><td>{safe_message}</td></tr>
    </table>
    <p>Have a great day ahead! 🌟</p>
    <p><strong>Warm regards,<br>{html.escape(cls._sender_name())}</strong></p>
  </body>
</html>
"""
            messages.append(
                Message(
                    subject="Thanks for getting in touch!",
                    recipients=[email],
                    html=html_body,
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
        try:
            msg = Message(
                subject="✅ ShubCodeX CMS — Test Email",
                recipients=[target],
                body="Your ShubCodeX Portfolio email configuration is working properly!",
            )
            cls._send_batch([msg])
            return True, f"Test email sent successfully to {target}!"
        except smtplib.SMTPAuthenticationError:
            return (
                False,
                "Gmail SMTP authentication failed. Make sure 2-Step Verification is ON and MAIL_PASS is a 16-character Gmail App Password.",
            )
        except Exception as exc:
            return False, f"Failed to send test email: {cls._format_smtp_error(exc)}"
