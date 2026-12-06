import logging
import os

import httpx

logger = logging.getLogger("crednova.sms")
ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
AUTH_TOKEN = os.environ.get("TWILIO_AUTH_TOKEN", "")
FROM_NUMBER = os.environ.get("TWILIO_FROM_NUMBER", "")


async def send_customer_reminder(*, to: str, name: str, loan_number: str, amount: float, due_text: str,
                                 opted_in: bool) -> dict:
    if not opted_in:
        return {"status": "skipped_no_consent"}
    if not all((ACCOUNT_SID, AUTH_TOKEN, FROM_NUMBER)):
        logger.warning("SMS reminder skipped: Twilio credentials are not configured")
        return {"status": "skipped_not_configured"}
    phone = to.strip()
    if len(phone) == 10 and phone.isdigit():
        phone = f"+91{phone}"
    if not phone.startswith("+") or not phone[1:].isdigit():
        return {"status": "failed", "reason": "Customer phone number is not in international format"}
    message = (
        f"CredNova: Dear {name}, this is a courteous reminder for loan {loan_number}. "
        f"INR {amount:,.0f} {due_text}. If already paid, please ignore this message. "
        "For help, contact your relationship agent."
    )
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.post(
                f"https://api.twilio.com/2010-04-01/Accounts/{ACCOUNT_SID}/Messages.json",
                auth=(ACCOUNT_SID, AUTH_TOKEN),
                data={"To": phone, "From": FROM_NUMBER, "Body": message},
            )
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        logger.warning("Twilio SMS failed with HTTP %s", exc.response.status_code)
        return {"status": "failed", "reason": "Twilio rejected the SMS request"}
    except httpx.HTTPError:
        logger.exception("Twilio SMS request failed")
        return {"status": "failed", "reason": "Twilio request failed"}
    return {"status": "sent"}
