"""Offline and Microsoft token-based Minecraft account management with refresh token support."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .. import USER_AGENT

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")

MS_TOKEN_URL = "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
LIVE_TOKEN_URL = "https://login.live.com/oauth20_token.srf"
DEFAULT_MSA_CLIENT_ID = "00000000402b5328"

XBL_AUTH_URL = "https://user.auth.xboxlive.com/user/authenticate"
XSTS_AUTH_URL = "https://xsts.auth.xboxlive.com/xsts/authorize"
MC_LOGIN_XBOX_URL = "https://api.minecraftservices.com/authentication/login_with_xbox"
MC_PROFILE_URL = "https://api.minecraftservices.com/minecraft/profile"
MC_SKINS_URL = "https://api.minecraftservices.com/minecraft/profile/skins"
MC_CAPE_ACTIVE_URL = "https://api.minecraftservices.com/minecraft/profile/capes/active"


@dataclass(frozen=True)
class Account:
    """Represents either an offline or Microsoft-token Minecraft account."""

    username: str
    uuid_str: str
    account_type: str = "offline"  # "offline" | "msa"
    access_token: str = "0"
    refresh_token: str = ""
    client_id: str = ""
    expires_at: int = 0

    @property
    def user_type(self) -> str:
        return "msa" if self.account_type == "msa" else "legacy"

    @property
    def is_microsoft(self) -> bool:
        return self.account_type == "msa"

    @property
    def can_refresh(self) -> bool:
        return self.is_microsoft and bool(self.refresh_token.strip())

    def is_expired(self, margin_seconds: int = 300) -> bool:
        if not self.is_microsoft:
            return False
        if not self.access_token or self.access_token == "0":
            return True
        if self.expires_at > 0 and time.time() >= (self.expires_at - margin_seconds):
            return True
        return False


# Backward-compatible alias
OfflineAccount = Account


def validate_username(username: str) -> str:
    """Validate and return a clean Minecraft username (3-16 chars, [A-Za-z0-9_])."""
    cleaned = username.strip()
    if not USERNAME_RE.match(cleaned):
        raise ValueError(
            "Username must be 3-16 characters using only letters, numbers, and underscores."
        )
    return cleaned


def offline_uuid(username: str) -> str:
    """Generate Mojang-compatible deterministic UUID v3 for 'OfflinePlayer:<username>'."""
    raw = bytearray(hashlib.md5(f"OfflinePlayer:{username}".encode("utf-8")).digest())
    raw[6] = (raw[6] & 0x0F) | 0x30  # version 3
    raw[8] = (raw[8] & 0x3F) | 0x80  # RFC 4122 variant
    return str(uuid.UUID(bytes=bytes(raw)))


def make_offline_account(username: str) -> Account:
    """Create a validated offline Account with deterministic offline UUID."""
    valid = validate_username(username)
    return Account(username=valid, uuid_str=offline_uuid(valid), account_type="offline", access_token="0")


# Xbox error codes: https://wiki.vg/Microsoft_Authentication_Scheme
XSTS_ERRORS = {
    2148916227: "This account is banned from Xbox.",
    2148916233: "This Microsoft account has no Xbox profile yet. Sign in once at xbox.com, then try again.",
    2148916235: "Xbox Live isn't available in this account's country.",
    2148916236: "This account needs adult verification on xbox.com.",
    2148916237: "This account needs adult verification on xbox.com.",
    2148916238: "This is a child account. An adult must add it to a Microsoft family first.",
}


def _json_request(
    url: str,
    payload: Dict[str, Any] | None = None,
    headers: Dict[str, str] | None = None,
    timeout: int = 15,
) -> Dict[str, Any]:
    req_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = None
    method = "GET"
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        req_headers["Content-Type"] = "application/json"
        method = "POST"
    req = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _form_post_json(url: str, form_data: Dict[str, str], timeout: int = 15) -> Dict[str, Any]:
    encoded = urllib.parse.urlencode(form_data).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=encoded,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_minecraft_profile(
    mc_access_token: str,
    refresh_token: str = "",
    client_id: str = "",
    expires_at: int = 0,
) -> Account:
    """Validate a Minecraft Services access token and fetch the player's username and UUID."""
    token = mc_access_token.strip()
    if not token:
        raise ValueError("Access token cannot be empty.")
    data = _json_request(MC_PROFILE_URL, headers={"Authorization": f"Bearer {token}"})
    raw_id = str(data.get("id") or "").strip()
    name = str(data.get("name") or "").strip()
    if not raw_id or not name:
        raise RuntimeError("Token is valid but this account does not own Minecraft Java Edition.")
    formatted_uuid = str(uuid.UUID(raw_id))
    return Account(
        username=name,
        uuid_str=formatted_uuid,
        account_type="msa",
        access_token=token,
        refresh_token=refresh_token.strip(),
        client_id=client_id.strip(),
        expires_at=expires_at,
    )


def exchange_microsoft_token(
    ms_access_token: str,
    refresh_token: str = "",
    client_id: str = "",
) -> Account:
    """Exchange a Microsoft OAuth access token via Xbox Live -> XSTS -> Minecraft Services."""
    token = ms_access_token.strip()
    if not token:
        raise ValueError("Microsoft token cannot be empty.")

    rps_ticket = token if token.startswith(("d=", "t=")) else f"d={token}"
    xbl = _json_request(
        XBL_AUTH_URL,
        payload={
            "Properties": {
                "AuthMethod": "RPS",
                "SiteName": "user.auth.xboxlive.com",
                "RpsTicket": rps_ticket,
            },
            "RelyingParty": "http://auth.xboxlive.com",
            "TokenType": "JWT",
        },
    )
    xbl_token = xbl.get("Token")
    uhs = (((xbl.get("DisplayClaims") or {}).get("xui") or [{}])[0]).get("uhs")
    if not xbl_token or not uhs:
        raise RuntimeError("Xbox Live authentication failed: missing token or user hash.")

    try:
        xsts = _json_request(
            XSTS_AUTH_URL,
            payload={
                "Properties": {
                    "SandboxId": "RETAIL",
                    "UserTokens": [xbl_token],
                },
                "RelyingParty": "rp://api.minecraftservices.com/",
                "TokenType": "JWT",
            },
        )
    except urllib.error.HTTPError as exc:
        try:
            code = int(json.loads(exc.read().decode("utf-8", errors="replace")).get("XErr") or 0)
        except (ValueError, AttributeError, OSError):
            code = 0
        if code in XSTS_ERRORS:
            raise RuntimeError(XSTS_ERRORS[code]) from exc
        raise
    xsts_token = xsts.get("Token")
    if not xsts_token:
        raise RuntimeError("XSTS authorization failed.")

    mc_auth = _json_request(
        MC_LOGIN_XBOX_URL,
        payload={"identityToken": f"XBL3.0 x={uhs};{xsts_token}"},
    )
    mc_token = str(mc_auth.get("access_token") or "").strip()
    if not mc_token:
        raise RuntimeError("Minecraft Services login failed: missing access_token.")

    expires_in = int(mc_auth.get("expires_in") or 86400)
    expires_at = int(time.time()) + max(60, expires_in)
    return fetch_minecraft_profile(
        mc_token,
        refresh_token=refresh_token,
        client_id=client_id,
        expires_at=expires_at,
    )


def refresh_microsoft_token(
    refresh_token: str,
    client_id: str = "",
) -> Tuple[str, str, str]:
    """
    Use a Microsoft OAuth refresh token to obtain a fresh (ms_access_token, new_refresh_token, used_client_id).
    Supports both Azure App Registration GUID client IDs (Prism Launcher) and legacy Live client ID.
    """
    rt = refresh_token.strip()
    if not rt:
        raise ValueError("Refresh token cannot be empty.")

    cid = client_id.strip() or DEFAULT_MSA_CLIENT_ID
    if cid == DEFAULT_MSA_CLIENT_ID:
        attempts = [
            (
                LIVE_TOKEN_URL,
                {
                    "client_id": cid,
                    "refresh_token": rt,
                    "grant_type": "refresh_token",
                    "scope": "service::user.auth.xboxlive.com::MBI_SSL",
                },
            )
        ]
    else:
        attempts = [
            (
                MS_TOKEN_URL,
                {
                    "client_id": cid,
                    "refresh_token": rt,
                    "grant_type": "refresh_token",
                    "scope": "XboxLive.SignIn XboxLive.offline_access",
                },
            ),
            (
                MS_TOKEN_URL,
                {
                    "client_id": cid,
                    "refresh_token": rt,
                    "grant_type": "refresh_token",
                    "scope": "XboxLive.signin offline_access",
                },
            ),
            (
                MS_TOKEN_URL,
                {
                    "client_id": cid,
                    "refresh_token": rt,
                    "grant_type": "refresh_token",
                },
            ),
        ]

    last_err: Optional[str] = None
    for url, form in attempts:
        try:
            resp = _form_post_json(url, form)
            new_access = str(resp.get("access_token") or "").strip()
            new_refresh = str(resp.get("refresh_token") or rt).strip()
            if not new_access:
                raise RuntimeError("Microsoft OAuth refresh did not return an access_token.")
            return new_access, new_refresh, cid
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                body = json.loads(exc.read().decode("utf-8", errors="replace"))
                detail = body.get("error_description") or body.get("error") or ""
            except Exception:
                pass
            last_err = f"HTTP {exc.code}: {detail}" if detail else f"HTTP {exc.code}: {exc.reason}"
            if exc.code != 400:
                break

    raise RuntimeError(f"Microsoft token refresh failed ({last_err}).")


def refresh_microsoft_account(refresh_token: str, client_id: str = "") -> Account:
    """Refresh a Microsoft OAuth refresh token all the way to a fresh Minecraft Services Account."""
    ms_access, new_refresh, used_cid = refresh_microsoft_token(refresh_token, client_id=client_id)
    return exchange_microsoft_token(ms_access, refresh_token=new_refresh, client_id=used_cid)


def login_with_token(
    token: str = "",
    refresh_token: str = "",
    client_id: str = "",
) -> Account:
    """
    Authenticate with a Minecraft Services Bearer token, Microsoft OAuth access token,
    and/or Microsoft OAuth refresh token.
    """
    cleaned = token.strip()
    if cleaned.lower().startswith("bearer "):
        cleaned = cleaned[7:].strip()
    rt = refresh_token.strip()
    cid = client_id.strip()

    if not cleaned and rt:
        return refresh_microsoft_account(rt, client_id=cid)
    if not cleaned:
        raise ValueError("Please provide an access token and/or a refresh token.")

    try:
        return fetch_minecraft_profile(cleaned, refresh_token=rt, client_id=cid)
    except urllib.error.HTTPError as exc:
        if exc.code not in (401, 403):
            raise RuntimeError(f"Minecraft Services error (HTTP {exc.code}).") from exc

    try:
        return exchange_microsoft_token(cleaned, refresh_token=rt, client_id=cid)
    except urllib.error.HTTPError as exc:
        if rt:
            return refresh_microsoft_account(rt, client_id=cid)
        raise RuntimeError(
            f"Token rejected by Minecraft Services and Microsoft/Xbox Live (HTTP {exc.code}). "
            "Check that the token is valid and not expired."
        ) from exc


_REFRESH_LOCK = threading.Lock()


def ensure_fresh_account(
    paths: Any,
    cfg: Any,
    username: Optional[str] = None,
    force: bool = False,
    log: Optional[Callable[[str], None]] = None,
) -> Account:
    """
    Resolve an account and automatically refresh its Microsoft token if expired (or force=True).
    Persists rotated tokens safely to config.json.
    """
    with _REFRESH_LOCK:  # the play button and Friends may ask at the same time, and a refresh token works once
        return _ensure_fresh_account(paths, cfg, username, force, log)


def _ensure_fresh_account(
    paths: Any, cfg: Any, username: Optional[str], force: bool, log: Optional[Callable[[str], None]]
) -> Account:
    from .config import save_config

    acc = cfg.resolve_account(username)
    if not acc.is_microsoft:
        return acc
    if not acc.can_refresh:
        return acc
    if not force and not acc.is_expired():
        return acc

    if log:
        log(f"Refreshing Microsoft token for {acc.username}...")
    fresh = refresh_microsoft_account(acc.refresh_token, client_id=acc.client_id)
    if fresh.username != acc.username and fresh.uuid_str == acc.uuid_str:
        # The player changed their Minecraft name: rename the entry instead of leaving a dead copy
        cfg.msa_accounts.pop(acc.username, None)
        cfg.accounts = [a for a in cfg.accounts if a != fresh.username]
        cfg.accounts = [fresh.username if a == acc.username else a for a in cfg.accounts]
        if cfg.active_account == acc.username:
            cfg.active_account = fresh.username
    if fresh.username not in cfg.accounts:
        cfg.accounts.append(fresh.username)
    cfg.msa_accounts[fresh.username] = {
        "uuid": fresh.uuid_str,
        "access_token": fresh.access_token,
        "refresh_token": fresh.refresh_token,
        "client_id": fresh.client_id,
        "expires_at": fresh.expires_at,
    }
    save_config(paths, cfg)
    if log:
        log(f"Refreshed Microsoft token for {fresh.username}.")
    return fresh


@dataclass(frozen=True)
class CapeInfo:
    """Represents a Mojang cape owned by a Microsoft Minecraft account."""

    cape_id: str
    alias: str
    active: bool
    url: str = ""


def fetch_owned_capes(mc_access_token: str) -> List[CapeInfo]:
    """Fetch the list of capes owned by a Microsoft Minecraft account."""
    token = mc_access_token.strip()
    if not token or token == "0":
        raise ValueError("A Microsoft account is required to list capes.")
    data = _json_request(MC_PROFILE_URL, headers={"Authorization": f"Bearer {token}"})
    capes: List[CapeInfo] = []
    for c in data.get("capes") or []:
        cid = str(c.get("id") or "").strip()
        if not cid:
            continue
        capes.append(
            CapeInfo(
                cape_id=cid,
                alias=str(c.get("alias") or cid),
                active=str(c.get("state") or "").upper() == "ACTIVE",
                url=str(c.get("url") or ""),
            )
        )
    return capes


def upload_minecraft_skin(mc_access_token: str, png_path: Path, variant: str = "classic") -> Dict[str, Any]:
    """Upload a local PNG skin file to Mojang Minecraft Services ('classic' or 'slim')."""
    token = mc_access_token.strip()
    if not token or token == "0":
        raise ValueError("A Microsoft account is required to change your skin.")
    if not png_path.is_file():
        raise FileNotFoundError(f"Skin PNG not found: {png_path}")
    var = "slim" if variant.lower() == "slim" else "classic"
    png_bytes = png_path.read_bytes()
    if not png_bytes.startswith(b"\x89PNG"):
        raise ValueError("Skin file must be a valid PNG image (64x64 or 64x32).")

    boundary = f"----PiMcLauncher{uuid.uuid4().hex}"
    crlf = b"\r\n"
    body = bytearray()
    body += f"--{boundary}".encode("ascii") + crlf
    body += b'Content-Disposition: form-data; name="variant"' + crlf + crlf
    body += var.encode("ascii") + crlf
    body += f"--{boundary}".encode("ascii") + crlf
    body += b'Content-Disposition: form-data; name="file"; filename="skin.png"' + crlf
    body += b"Content-Type: image/png" + crlf + crlf
    body += png_bytes + crlf
    body += f"--{boundary}--".encode("ascii") + crlf

    req = urllib.request.Request(
        MC_SKINS_URL,
        data=bytes(body),
        headers={
            "User-Agent": USER_AGENT,
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        raise RuntimeError(f"Skin upload failed (HTTP {exc.code}): {detail}") from exc


def set_active_cape(mc_access_token: str, cape_id: Optional[str]) -> None:
    """Equip a cape by cape_id, or hide the active cape when cape_id is None/empty."""
    token = mc_access_token.strip()
    if not token or token == "0":
        raise ValueError("A Microsoft account is required to change your cape.")
    if cape_id:
        data = json.dumps({"capeId": cape_id}).encode("utf-8")
        req = urllib.request.Request(
            MC_CAPE_ACTIVE_URL,
            data=data,
            headers={
                "User-Agent": USER_AGENT,
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            method="PUT",
        )
    else:
        req = urllib.request.Request(
            MC_CAPE_ACTIVE_URL,
            headers={
                "User-Agent": USER_AGENT,
                "Authorization": f"Bearer {token}",
            },
            method="DELETE",
        )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        raise RuntimeError(f"Cape update failed (HTTP {exc.code}): {detail}") from exc
