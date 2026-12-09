"""Microsoft Entra sign-in: who is signed in, from the request headers.

Sign-in is off unless the app setting ``AURA_AUTH`` is ``entra``. While it is off, the person acting
comes from the ``X-Aura-Person`` header that the "Viewing as" menu sets (the local demo).

When it is on, Azure signs the person in before the request reaches the API (Static Web Apps or App
Service authentication) and passes them in the ``X-MS-CLIENT-PRINCIPAL`` header: base64-encoded JSON
with a list of claims. ``X-Aura-Person`` is then ignored, so nobody can act as someone else.

This module only reads the header. Matching the signed-in user to a person on the People list is
:func:`aura_api.people_admin.signed_in_person`, and roles always come from that list, never from Entra.
"""

from __future__ import annotations

import base64
import binascii
import json
import os

PRINCIPAL_HEADER = "x-ms-client-principal"
LOGIN_URL = "/.auth/login/aad"
LOGOUT_URL = "/.auth/logout"

# Claim types, short and long forms, as Entra and the two Azure hosts send them.
OID_CLAIMS = ("http://schemas.microsoft.com/identity/claims/objectidentifier", "oid")
EMAIL_CLAIMS = ("preferred_username", "email", "emails", "upn",
                "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress",
                "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/upn")
NAME_CLAIMS = ("name", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/name")


def enabled() -> bool:
    """True when the app setting ``AURA_AUTH`` asks for Microsoft Entra sign-in."""
    return (os.environ.get("AURA_AUTH") or "").strip().lower() == "entra"


def principal(headers: dict) -> dict | None:
    """The signed-in user as ``{"entraId", "email", "name"}``, or None when the header is missing or unreadable.

    ``email`` is lowercase, like the emails on the People list. ``entraId`` (the Entra object ID) is
    None if Azure did not pass that claim; matching then falls back to email.
    """
    raw = next((v for k, v in headers.items() if k.lower() == PRINCIPAL_HEADER), None)
    if not raw:
        return None
    try:
        data = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8"))
    except (ValueError, binascii.Error, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    claims: dict[str, str] = {}
    for c in data.get("claims") or []:
        if isinstance(c, dict) and c.get("typ") and c.get("val") and c["typ"] not in claims:
            claims[c["typ"]] = str(c["val"])

    def first(types) -> str:
        return next((claims[t] for t in types if claims.get(t)), "")

    email = first(EMAIL_CLAIMS)
    if not email and "@" in str(data.get("userDetails") or ""):  # Static Web Apps puts the sign-in name here
        email = str(data["userDetails"])
    email = email.strip().lower()
    entra_id = first(OID_CLAIMS).strip() or None
    if not email and not entra_id:
        return None
    return {"entraId": entra_id, "email": email, "name": first(NAME_CLAIMS).strip() or email}


def encode(email: str, name: str = "", entra_id: str | None = None) -> str:
    """A ``X-MS-CLIENT-PRINCIPAL`` value for this user. Used by the dev server and the tests, never in Azure."""
    claims = [{"typ": "preferred_username", "val": email}] + ([{"typ": "name", "val": name}] if name else []) \
        + ([{"typ": OID_CLAIMS[0], "val": entra_id}] if entra_id else [])
    body = {"identityProvider": "aad", "userDetails": email, "userRoles": ["anonymous", "authenticated"], "claims": claims}
    return base64.b64encode(json.dumps(body).encode("utf-8")).decode("ascii")
