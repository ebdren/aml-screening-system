"""Prints three new random secrets for Railway. Nothing is saved."""
import secrets
for name in ("BD_PASSWORD", "OFFICER_PASSWORD", "ZOHO_SHARED_SECRET"):
    print(f"{name}={secrets.token_urlsafe(24)}")
