import os
import re
import json
import ipaddress
import logging
from html import escape
from html.parser import HTMLParser
from urllib.parse import urlparse

import httpx

logger = logging.getLogger("recoveriq.email")
EMAIL_BASE_URL = "https://integrations.emergentagent.com"
EMAIL_KEY = os.environ["EMERGENT_EMAIL_KEY"]
EMAIL_FROM_NAME = os.environ["EMAIL_FROM_NAME"]
EMAIL_REPLY_TO = os.environ.get("EMAIL_REPLY_TO")
DEMO_DOMAINS = ("example.com", "example.org", "demo.recoveriq.in")

_SHORTENERS = ("bit.ly", "tinyurl.com", "t.co", "is.gd", "cutt.ly", "goo.gl", "rebrand.ly")
_CRED_ASK = ("reply with your password", "reply with the code", "send your password", "cvv",
             "send us your password", "enter your password below", "confirm your card number",
             "your full card number", "seed phrase", "recovery phrase", "verify your card",
             "social security number", "confirm your bank details")
_HOSTISH = re.compile(r"\b(?:https?://)?((?:[a-z0-9-]+\.)+[a-z]{2,})", re.I)


def _host_ok(host: str) -> bool:
    if not host or "xn--" in host:
        return False
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        pass
    return not any(host == s or host.endswith("." + s) for s in _SHORTENERS)


def _same_site(shown: str, real: str) -> bool:
    return shown == real or real.endswith("." + shown) or shown.endswith("." + real)


class _EmailScan(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.urls, self.anchors = set(), [], []
        self._href, self._text = None, []

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag.lower())
        self.urls += [v for k, v in attrs if k.lower() in ("href", "src") and v]
        if tag.lower() == "a":
            self._href = dict((k.lower(), v) for k, v in attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == "a" and self._href is not None:
            self.anchors.append((self._href, "".join(self._text)))
            self._href, self._text = None, []


def _assert_safe_email(subject: str, html: str) -> None:
    scan = _EmailScan(); scan.feed(html)
    if scan.tags & {"form", "input", "textarea", "select"}:
        raise ValueError("No forms or input fields in email (G2)")
    body = f"{subject}\n{html}".lower()
    for p in _CRED_ASK:
        if p in body:
            raise ValueError(f"Email asks the recipient for credentials: {p!r} (G2)")
    for url in scan.urls:
        low = url.strip().lower()
        if low.startswith(("mailto:", "tel:", "cid:", "#")):
            continue
        if not low.startswith("https://"):
            raise ValueError(f"Email links/assets must be absolute https: {url!r} (G3)")
        host = urlparse(low).hostname or ""
        if not _host_ok(host) or urlparse(low).username is not None:
            raise ValueError(f"Shortened, numeric-host or credential-bearing URL: {url!r} (G3)")
    for href, text in scan.anchors:
        real = urlparse(href.strip().lower()).hostname or ""
        if not real:
            continue
        for m in _HOSTISH.finditer(text):
            if not _same_site(m.group(1).lower(), real):
                raise ValueError(f"Anchor text {m.group(1)!r} != real link host {real!r} (G3)")


async def send_email(*, to: str, subject: str, html: str) -> dict:
    """Returns {"status": "sent"|"skipped_demo"|"failed", ...}; never raises into business flows."""
    if to.lower().endswith(DEMO_DOMAINS) or "+clerk_test" in to.lower():
        logger.info("Email skipped for demo address")
        return {"status": "skipped_demo"}
    _assert_safe_email(subject, html)
    payload = {"to": [to], "subject": subject, "html": html, "from_name": EMAIL_FROM_NAME}
    if EMAIL_REPLY_TO:
        payload["contact_email"] = EMAIL_REPLY_TO
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(f"{EMAIL_BASE_URL}/api/v1/email/send", headers={"X-Email-Key": EMAIL_KEY}, json=payload)
        resp.raise_for_status()
        return {"status": "sent", "id": resp.json().get("id")}
    except httpx.HTTPStatusError as e:
        try:
            body = e.response.json()
        except (ValueError, json.JSONDecodeError):
            body = {}
        logger.warning("Email not sent (%s): %s", e.response.status_code, body.get("code") or body.get("message", ""))
        return {"status": "failed", "code": body.get("code", "")}
    except Exception as e:
        logger.error("Email send error: %s", e)
        return {"status": "failed"}


def _wrap(inner: str) -> str:
    return ('<table role="presentation" width="100%"><tr><td style="padding:24px;font-family:Arial,sans-serif;color:#1e293b">'
            f'{inner}<p style="font-size:12px;color:#888">Sent by {escape(EMAIL_FROM_NAME)}. We never ask for your password, '
            'OTP or card details by email.</p></td></tr></table>')


async def send_staff_email(to: str, name: str, title: str, message: str) -> dict:
    html = _wrap(f"<p>Hi {escape(name)},</p><p><strong>{escape(title)}</strong></p><p>{escape(message)}</p>"
                 "<p>Sign in to RecoverIQ to view the details.</p>")
    return await send_email(to=to, subject=f"{EMAIL_FROM_NAME}: {title}", html=html)


async def send_customer_reminder(to: str, name: str, loan_number: str, amount: float, due_text: str) -> dict:
    html = _wrap(f"<p>Dear {escape(name)},</p><p>This is a courteous reminder regarding your loan account "
                 f"<strong>{escape(loan_number)}</strong>. An amount of <strong>INR {amount:,.0f}</strong> {escape(due_text)}.</p>"
                 "<p>If you have already paid, please ignore this message. If you are facing difficulty, please contact "
                 "your relationship agent and we will work out a suitable plan with you.</p>")
    return await send_email(to=to, subject=f"Payment reminder for loan {loan_number}", html=html)
