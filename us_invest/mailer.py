"""Gmail SMTP delivery for the daily US portfolio report."""
from __future__ import annotations

import smtplib
import ssl
from datetime import date
from email.message import EmailMessage
from typing import Callable

from us_invest.report import PortfolioReport, render_html, render_text


class MailerError(RuntimeError):
    pass


def build_message(report: PortfolioReport, sender: str, recipient: str) -> EmailMessage:
    message = EmailMessage()
    message["Subject"] = f"US portfolio daily report — {report.report_date.isoformat()}"
    message["From"] = sender
    message["To"] = recipient
    message.set_content(render_text(report))
    message.add_alternative(render_html(report), subtype="html")
    return message


def send_report(
    report: PortfolioReport,
    sender: str,
    app_password: str,
    recipient: str,
    *,
    smtp_factory: Callable = smtplib.SMTP_SSL,
) -> None:
    if not sender or not app_password or not recipient:
        raise MailerError("Set GMAIL_ADDRESS, GMAIL_APP_PASSWORD, and EMAIL_TO.")
    message = build_message(report, sender, recipient)
    context = ssl.create_default_context()
    try:
        with smtp_factory("smtp.gmail.com", 465, context=context, timeout=30) as smtp:
            smtp.login(sender, app_password)
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError as exc:
        raise MailerError(
            "Gmail rejected the app password. Check 2-Step Verification and create a new app password."
        ) from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise MailerError(f"Could not send report through Gmail SMTP: {exc}") from exc
