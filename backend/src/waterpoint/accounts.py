"""Accounts: who quotes, what they follow, and what their choices add up to.

An account has
  a portfolio   its positions: per NGO the rate at which it would lend, an amount of money
                and how sure it is. All positions together may not exceed BUDGET_EUR; nothing
                is paid. A position weighs in the NGO's market rate by amount x confidence
                (market.quote_weight), and cancelling it takes the quote out again
  trackers      NGOs it follows without quoting, with the market rate on the day it started
  an impact score, from the portfolio: the share of districts that improved where its
                NGOs worked, weighted by the money in each position (contribution.py). NGOs
                without a measured district do not count for or against it.

Sign-in is a name and a password, nothing else: no e-mail, so there is no way to reset a
forgotten password. Passwords are stored as salted scrypt hashes, sessions as the hash of a
random token that the browser keeps in a cookie.
"""

import hashlib
import re
import secrets
import uuid
from datetime import UTC, datetime

from waterpoint import contribution, market

NAME = re.compile(r"[A-Za-z0-9_.-]{3,30}")
MIN_PASSWORD = 8
SESSION_DAYS = 30
BUDGET_EUR = 1000  # what one account can have invested at a time


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _scrypt(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt)}"


def password_matches(password: str, stored: str) -> bool:
    salt, digest = stored.split("$")
    return secrets.compare_digest(_scrypt(password, bytes.fromhex(salt)), digest)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def register(con, name: str, password: str) -> dict:
    """Create an account and return it as {id, name}. ValueError says what is wrong with the input."""
    if not NAME.fullmatch(name):
        raise ValueError("A name has 3 to 30 letters, digits, dots, dashes or underscores.")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"A password has at least {MIN_PASSWORD} characters.")
    if con.execute("SELECT 1 FROM account WHERE lower(name) = lower(?)", [name]).fetchone():
        raise ValueError("That name is taken.")
    account_id = uuid.uuid4().hex
    con.execute(
        "INSERT INTO account VALUES (?, ?, ?, ?)", [account_id, name, hash_password(password), _now()]
    )
    return {"id": account_id, "name": name}


def check_login(con, name: str, password: str) -> dict | None:
    """The account as {id, name} if name and password fit."""
    row = con.execute(
        "SELECT id, name, password_hash FROM account WHERE lower(name) = lower(?)", [name]
    ).fetchone()
    return {"id": row[0], "name": row[1]} if row and password_matches(password, row[2]) else None


def start_session(con, account_id: str) -> str:
    """A new session for the account; returns the token for the cookie."""
    token = secrets.token_urlsafe(32)
    con.execute("INSERT INTO session VALUES (?, ?, ?)", [_token_hash(token), account_id, _now()])
    return token


def end_session(con, token: str) -> None:
    con.execute("DELETE FROM session WHERE token_hash = ?", [_token_hash(token)])


def account_of(con, token: str | None) -> dict | None:
    """The account a session token belongs to, as {id, name}."""
    if not token:
        return None
    row = con.execute(
        f"""SELECT a.id, a.name FROM session s JOIN account a ON a.id = s.account_id
            WHERE s.token_hash = ? AND s.created_at > now()::TIMESTAMP - INTERVAL {SESSION_DAYS} DAY""",
        [_token_hash(token)],
    ).fetchone()
    return {"id": row[0], "name": row[1]} if row else None


def delete(con, account_id: str) -> None:
    """Erase an account and everything that belongs to it: its positions (which also leave
    the market rates), its trackers and its sessions."""
    for table in ("quote", "tracker", "session"):
        con.execute(f"DELETE FROM {table} WHERE account_id = ?", [account_id])
    con.execute("DELETE FROM account WHERE id = ?", [account_id])


# --- trackers and portfolio ---------------------------------------------------


def track(con, account_id: str, org_id: str) -> None:
    """Follow an NGO from now on. KeyError if it is not in the market."""
    entry = market.entries(con, [org_id])
    if not entry:
        raise KeyError(org_id)
    con.execute(
        "INSERT INTO tracker VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING",
        [account_id, org_id, entry[0]["market_rate_pct"], _now()],
    )


def untrack(con, account_id: str, org_id: str) -> None:
    con.execute("DELETE FROM tracker WHERE account_id = ? AND organisation_id = ?", [account_id, org_id])


def buy(con, account_id: str, org_id: str, rate_pct: float, amount_eur: float, confidence: float) -> None:
    """Open the account's position in an NGO, or replace the one it has. KeyError if the NGO
    is not in the market, ValueError if the input or the budget does not allow it."""
    if amount_eur <= 0 or not 0 < confidence <= 1:
        raise ValueError("A position has an amount above zero and a confidence up to 100 per cent.")
    elsewhere = con.execute(
        "SELECT coalesce(sum(amount_eur), 0) FROM quote WHERE account_id = ? AND organisation_id <> ?",
        [account_id, org_id],
    ).fetchone()[0]
    if elsewhere + amount_eur > BUDGET_EUR:
        raise ValueError(f"Only {BUDGET_EUR - elsewhere:,.0f} of your {BUDGET_EUR:,} euros are left.")
    market.add_quote(con, org_id, rate_pct, account_id, amount_eur, confidence)


def withdraw(con, account_id: str, org_id: str) -> None:
    """Cancel the position in an NGO: the account's quote for it no longer exists, so it
    drops out of the NGO's market rate too."""
    con.execute("DELETE FROM quote WHERE account_id = ? AND organisation_id = ?", [account_id, org_id])


def impact_of(con, org_id: str) -> dict:
    """How many of an NGO's measured districts improved, and the verdict on it (see
    contribution.py). All zero for an NGO without a located activity."""
    row = con.execute(
        f"SELECT {contribution.PLACES}, verdict FROM ngo_contribution WHERE organisation_id = ?", [org_id]
    ).fetchone()
    return dict(zip(("measured", "improved", "verdict"), row or (0, 0, None), strict=True))


def impact_score(holdings: list[dict]) -> dict:
    """The account's impact score from its portfolio: the per cent of districts that improved
    where its NGOs worked, each NGO weighted by the money in the position. A district without
    any NGO improves contribution.BASE_RATE of the time, so that is the score of picking
    blindly. None while none of its NGOs has a measured district."""
    measured = [h for h in holdings if h["impact"]["measured"]]
    weight = sum(h["amount_eur"] or 0 for h in measured)
    score = None
    if weight:
        rates = sum(
            (h["amount_eur"] or 0) * h["impact"]["improved"] / h["impact"]["measured"] for h in measured
        )
        score = round(100 * rates / weight)
    return {
        "score": score,
        "base_score": round(100 * contribution.BASE_RATE),
        "improved": sum(h["impact"]["improved"] for h in measured),
        "measured": sum(h["impact"]["measured"] for h in measured),
        "measured_ngos": len(measured),
        "ngos": len(holdings),
    }


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def overview(con, account: dict) -> dict:
    """Everything the account's page shows: portfolio, trackers and the scores from them."""
    quoted = con.execute(
        f"""SELECT organisation_id, rate_pct, created_at, amount_eur, confidence FROM ({market.COUNTED_QUOTES})
            WHERE account_id = ? ORDER BY created_at DESC""",
        [account["id"]],
    ).fetchall()
    stakes = {org: {"amount_eur": amount, "confidence": sure} for org, _, _, amount, sure in quoted}
    quoted = [row[:3] for row in quoted]
    tracked = con.execute(
        "SELECT organisation_id, rate_pct, created_at FROM tracker WHERE account_id = ? ORDER BY created_at DESC",
        [account["id"]],
    ).fetchall()
    rows = {e["id"]: e for e in market.entries(con, [org for org, _, _ in quoted + tracked])}

    def listed(found, rate_key):  # an NGO that has left the market since is left out
        return [
            {
                **rows[org],
                rate_key: rate,
                "since": at.isoformat(timespec="seconds"),
                "impact": impact_of(con, org),
            }
            for org, rate, at in found
            if org in rows
        ]

    portfolio = [{**h, **stakes[h["id"]]} for h in listed(quoted, "my_rate_pct")]
    return {
        "account": {"name": account["name"]},
        "portfolio": portfolio,
        "trackers": listed(tracked, "rate_at_start_pct"),
        "impact": impact_score(portfolio),
        "budget_eur": BUDGET_EUR,
        "invested_eur": sum(h["amount_eur"] or 0 for h in portfolio),
        "mean_my_rate_pct": _mean([h["my_rate_pct"] for h in portfolio]),
        "mean_market_rate_pct": _mean([h["market_rate_pct"] for h in portfolio]),
    }
