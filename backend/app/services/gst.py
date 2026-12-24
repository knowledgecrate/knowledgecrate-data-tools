"""GST details for paid plans (Admin → Plans → GST) and the price arithmetic that uses them.

Nothing here is a tax ruling: the owner (with their CA) chooses whether they are registered, the rate,
the SAC code and whether prices include GST. This module only checks the details are well formed and
does the sums consistently. The same state list and GSTIN check live in frontend/src/lib/gst.ts.
"""
from __future__ import annotations

# GST state codes (first two digits of a GSTIN). 25 (Daman and Diu) merged into 26 in 2020; 28 is old Andhra Pradesh.
STATES: dict[str, str] = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh", "05": "Uttarakhand",
    "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh", "10": "Bihar", "11": "Sikkim",
    "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur", "15": "Mizoram", "16": "Tripura", "17": "Meghalaya",
    "18": "Assam", "19": "West Bengal", "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra", "29": "Karnataka", "30": "Goa",
    "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu", "34": "Puducherry", "35": "Andaman and Nicobar Islands",
    "36": "Telangana", "37": "Andhra Pradesh", "38": "Ladakh", "97": "Other Territory",
}

_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MAX_RATE = 40


def gstin_check_char(first14: str) -> str:
    """Check character of a GSTIN (the 15th): weights 1,2,1,2… over base-36 values, digits of each product summed in base 36."""
    total = 0
    for i, ch in enumerate(first14):
        p = _CHARS.index(ch) * (2 if i % 2 else 1)
        total += p // 36 + p % 36
    return _CHARS[(36 - total % 36) % 36]


def gstin_problem(gstin: str) -> str | None:
    """None when the GSTIN is well formed; otherwise what's wrong, in words for the admin."""
    g = gstin.strip().upper()
    if len(g) != 15 or any(c not in _CHARS for c in g):
        return "A GSTIN is 15 letters and digits, e.g. 29ABCDE1234F1ZW."
    if g[:2] not in STATES:
        return "The first two digits of a GSTIN are a state code; these don't match any state."
    pan = g[2:12]
    if not (pan[:5].isalpha() and pan[5:9].isdigit() and pan[9].isalpha()):
        return "Characters 3 to 12 of a GSTIN are the PAN (5 letters, 4 digits, 1 letter)."
    if g[13] != "Z":
        return "The 14th character of a GSTIN is always Z."
    if gstin_check_char(g[:14]) != g[14]:
        return "The last character (check digit) doesn't match: please check for a typing mistake."
    return None


def check(body: dict, current: dict) -> dict:
    """Validate a partial update of the "tax" setting against the stored values; returns the cleaned body.
    Raises ValueError with a message for the admin."""
    out = dict(body)
    for k in ("gst_registered", "prices_include_gst"):
        if k in out and not isinstance(out[k], bool):
            raise ValueError(f"{k} must be true or false.")
    if "gstin" in out:
        if not isinstance(out["gstin"], str):
            raise ValueError("GSTIN must be text.")
        out["gstin"] = out["gstin"].strip().upper()
    if "state_code" in out and (not isinstance(out["state_code"], str) or (out["state_code"] and out["state_code"] not in STATES)):
        raise ValueError("Choose the state you are registered in.")
    if "sac_code" in out:
        sac = str(out["sac_code"]).strip()
        if sac and not (len(sac) == 6 and sac.isdigit() and sac.startswith("99")):
            raise ValueError("A SAC code for services is 6 digits starting with 99, e.g. 998314.")
        out["sac_code"] = sac
    if "invoice_prefix" in out:
        pre = str(out["invoice_prefix"]).strip().upper()
        if not (1 <= len(pre) <= 4 and pre.isascii() and pre.isalnum()):
            raise ValueError("Invoice prefix: 1 to 4 letters or digits, e.g. KC.")
        out["invoice_prefix"] = pre
    if "gst_rate_percent" in out:
        r = out["gst_rate_percent"]
        if not isinstance(r, int) or isinstance(r, bool) or not 1 <= r <= MAX_RATE:
            raise ValueError(f"GST rate must be a whole number from 1 to {MAX_RATE}.")
    merged = {**current, **out}
    if merged.get("gstin"):
        problem = gstin_problem(merged["gstin"])
        if problem:
            raise ValueError(problem)
    if merged.get("gst_registered"):
        if not merged.get("gstin"):
            raise ValueError("Enter your GSTIN, or switch off 'Registered under GST'.")
        if not merged.get("state_code"):
            raise ValueError("Choose the state you are registered in.")
    if merged.get("gstin") and merged.get("state_code") and merged["gstin"][:2] != merged["state_code"]:
        raise ValueError(f"Your GSTIN starts with {merged['gstin'][:2]} ({STATES.get(merged['gstin'][:2], 'unknown')}), "
                         f"but the state chosen is {STATES[merged['state_code']]}.")
    return out


def split(price_paise: int, rate: int, inclusive: bool) -> dict:
    """Price → taxable value, GST and total, in paise (GST rounded to the nearest paisa, halves up)."""
    if inclusive:
        base = (price_paise * 100 * 2 + (100 + rate)) // (2 * (100 + rate))
        return {"base": base, "gst": price_paise - base, "total": price_paise}
    gst = (price_paise * rate * 2 + 100) // 200
    return {"base": price_paise, "gst": gst, "total": price_paise + gst}


def public_view(cfg: dict) -> dict:
    """What the pricing page needs: whether GST applies and how prices are shown. Never the GSTIN or SAC."""
    on = bool(cfg.get("gst_registered"))
    return {"gst": on, "rate": int(cfg.get("gst_rate_percent") or 0) if on else 0,
            "inclusive": bool(cfg.get("prices_include_gst")) if on else True}
