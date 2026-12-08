"""Email service with validation, HTML escaping, timeout safety, and test diagnostics."""

from __future__ import annotations

import html
import logging
import smtplib
from typing import Tuple

from flask import current_app
from flask_mail import Message

logger = logging.getLogger(__name__)

PLACEHOLDER_EMAILS = {"", "your-gmail@gmail.com", "example@gmail.com"}
PLACEHOLDER_PASSWORDS = {"", "your-gmail-app-password"}


class EmailService:
    """Safely sends notification and confirmation emails via Flask-Mail."""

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
        # Google App Passwords are often pasted with spaces (16 chars in 4x4 groups)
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

    @classmethod
    def is_configured(cls) -> Tuple[bool, str]:
        user, pw = cls._clean_credentials()
        if not user or user.lower() in PLACEHOLDER_EMAILS:
            return False, "MAIL_USER is not configured (set your Gmail address in .env)."
        if not pw or pw in PLACEHOLDER_PASSWORDS:
            return False, "MAIL_PASS is not configured (set your 16-character Gmail App Password in .env)."
        return True, f"Configured ({user})"

    @classmethod
    def _send_message(cls, msg: Message) -> None:
        mail = current_app.extensions.get("mail")
        if not mail:
            raise RuntimeError("Mail extension is not initialized.")
        # Respect Flask-Mail testing/suppress or monkeypatched mail.send
        user, _ = cls._clean_credentials()
        if not msg.sender and user:
            msg.sender = (cls._sender_name(), user)
        mail.send(msg)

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
        admin_recipient = current_app.config.get("MAIL_USERNAME") or user

        try:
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
            admin_msg = Message(
                subject="📨 New Contact Request",
                recipients=[admin_recipient],
                body=admin_body,
                reply_to=email or None,
            )
            cls._send_message(admin_msg)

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
                user_msg = Message(
                    subject="Thanks for getting in touch!",
                    recipients=[email],
                    html=html_body,
                )
                cls._send_message(user_msg)

            return True, "Emails sent."
        except smtplib.SMTPAuthenticationError as exc:
            msg = "Gmail SMTP authentication failed. Check MAIL_USER and use a 16-character Gmail App Password in MAIL_PASS."
            logger.error("%s (%s)", msg, exc)
            return False, msg
        except Exception as exc:
            logger.error("Email send failed: %s", exc)
            return False, str(exc)

    @classmethod
    def send_test_email(cls, recipient: str = "") -> Tuple[bool, str]:
        """Verify live SMTP connection and send a test email."""
        configured, reason = cls.is_configured()
        if not configured:
            return False, reason

        user, _ = cls._clean_credentials()
        target = (recipient or user).strip()
        try:
            msg = Message(
                subject="✅ ShubCodeX CMS — Test Email",
                recipients=[target],
                body="Your ShubCodeX Portfolio email configuration is working properly!",
            )
            cls._send_message(msg)
            return True, f"Test email sent successfully to {target}!"
        except smtplib.SMTPAuthenticationError:
            return (
                False,
                "Gmail SMTP authentication failed. Make sure 2-Step Verification is ON and MAIL_PASS is a 16-character Gmail App Password.",
            )
        except Exception as exc:
            return False, f"Failed to send test email: {exc}"
