from datetime import datetime, timezone
import html
import re

from bs4 import BeautifulSoup

HIDDEN_COMPANY_PLACEHOLDER = "Company hidden (Hirify)"

_LEGAL_FORMS = re.compile(
    r"\b(ооо|ао|пао|ип|зао|оао|нпо|llc|inc\.?|ltd\.?|gmbh|corp\.?|co\.?|plc|sarl|bv|ab|ag)\b",
    re.IGNORECASE,
)

_CURRENCY_MAP = {
    "₽": "RUB",
    "руб": "RUB",
    "руб.": "RUB",
    "rub": "RUB",
    "rur": "RUB",
    "$": "USD",
    "usd": "USD",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
}

_BOILERPLATE_START = re.compile(
    r"^(привет|здравствуйте|добрый день|мы\s*[-—–]|о компании|about us|company overview|who we are)",
    re.IGNORECASE,
)


def clean_html(raw: str | None) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    if "<" in text and ">" in text:
        soup = BeautifulSoup(text, "lxml")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        for br in soup.find_all(["br", "p", "li", "div", "h1", "h2", "h3", "h4"]):
            br.append("\n")
        text = soup.get_text(" ", strip=False)
    lines = []
    for line in text.splitlines():
        cleaned = re.sub(r"[ \t\u00a0]+", " ", line).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def is_hidden_company(name: str | None) -> bool:
    if not name:
        return True
    low = name.strip().lower()
    return low in {
        "",
        "company hidden",
        "company hidden (hirify)",
        "hidden",
        "не указана",
        "компания скрыта",
        "анонимный работодатель",
        "confidential",
    }


def normalize_company_name(name: str | None) -> str:
    if is_hidden_company(name):
        return "__hidden_hirify__" if name and "hirify" in name.lower() else "__unknown__"
    val = (name or "").lower()
    val = re.sub(r"[«»\"'`“”„()\[\]{}]", " ", val)
    val = _LEGAL_FORMS.sub(" ", val)
    val = re.sub(r"[^a-zа-яё0-9]+", " ", val, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", val).strip() or "__unknown__"


def normalize_title(title: str) -> str:
    val = title.lower()
    val = re.sub(r"\((?:remote|удаленно|удалённо|full[- ]?time|part[- ]?time)\)", " ", val)
    val = re.sub(r"[^a-zа-яё0-9+#/]+", " ", val, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", val).strip()


def _detect_currency(text: str) -> str | None:
    low = text.lower()
    for token, code in _CURRENCY_MAP.items():
        if token in low:
            return code
    return None


def _parse_number_token(token: str) -> int | None:
    raw = token.lower().strip().replace("\u00a0", "").replace(" ", "").replace(",", "")
    if not raw:
        return None
    mult = 1
    if raw.endswith(("k", "к")):
        mult = 1000
        raw = raw[:-1]
    try:
        val = float(raw)
    except ValueError:
        return None
    return int(round(val * mult))


def parse_salary(
    text: str | None,
    min_val: int | float | None = None,
    max_val: int | float | None = None,
    currency: str | None = None,
) -> tuple[int | None, int | None, str | None, str | None]:
    curr = None
    if currency:
        curr = _CURRENCY_MAP.get(currency.strip().lower(), currency.strip().upper()[:8])

    s_min = int(round(min_val)) if min_val not in (None, 0, "") else None
    s_max = int(round(max_val)) if max_val not in (None, 0, "") else None
    display = re.sub(r"\s+", " ", (text or "").replace("\u00a0", " ")).strip() or None

    if s_min is not None or s_max is not None:
        if not display:
            sym = {"RUB": "₽", "USD": "$", "EUR": "€", "GBP": "£"}.get(curr or "", curr or "")
            if s_min and s_max and s_min != s_max:
                display = f"{s_min:,} – {s_max:,} {sym}".replace(",", " ").strip()
            else:
                val = s_min or s_max
                display = f"{val:,} {sym}".replace(",", " ").strip()
        return s_min, s_max, curr, display

    if not display:
        return None, None, None, None

    if curr is None:
        curr = _detect_currency(display)

    # Reject placeholder words
    low = display.lower()
    if any(p in low for p in ("не указан", "по договорен", "по договорён", "negotiable")):
        return None, None, None, None

    # Find numeric tokens like "41 500", "50k", "100,000", "25"
    nums_raw = re.findall(r"\d+(?:[\s\u00a0]\d{3})+|\d+(?:,\d{3})+|\d+(?:\.\d+)?[kк]?", display, re.I)
    parsed = [n for n in (_parse_number_token(x) for x in nums_raw) if n is not None and n > 0]
    if not parsed:
        return None, None, curr, display

    if len(parsed) >= 2:
        s_min, s_max = min(parsed[0], parsed[1]), max(parsed[0], parsed[1])
    else:
        s_min = s_max = parsed[0]
        if "до " in low or "up to" in low:
            s_min = None
            s_max = parsed[0]
        elif "от " in low or "from " in low:
            s_min = parsed[0]
            s_max = None

    return s_min, s_max, curr, display


def make_summary(title: str, description: str, max_len: int = 230) -> str:
    clean = re.sub(r"\s+", " ", description or "").strip()
    if not clean:
        return f"Подробности доступны на странице источника — проверьте условия и график для «{title}»."

    # Split into sentence-like chunks
    parts = re.split(r"(?<=[.!?])\s+|\s*\n+\s*", clean)
    chosen: list[str] = []
    for part in parts:
        p = part.strip(" -•·—")
        if len(p) < 25:
            continue
        if _BOILERPLATE_START.match(p) and len(parts) > 2:
            continue
        chosen.append(p)
        if sum(len(x) for x in chosen) >= max_len:
            break

    result = " ".join(chosen) if chosen else clean
    if len(result) > max_len:
        cut = result[:max_len].rsplit(" ", 1)[0]
        result = cut.rstrip(",.;:-") + "…"
    return result


_GEO_US_RE = re.compile(
    r"(?:us[- ]only|usa[- ]only|us[- ]remote|remote\s*\(usa?\)|\busa\b|\bu\.s\.a?\b|united states|north america|\bcanada\b|americas|\blatam\b|argentina|\bbrazil\b|\bmexico\b)",
    re.I,
)
_GEO_RU_RE = re.compile(
    r"(?:росси|\bрф\b|russia|москв|moscow|санкт-петербург|\bснг\b|\bcis\b|удалённо по рф|беларус|казахстан)",
    re.I,
)
_GEO_EU_RE = re.compile(
    r"(?:\bemea\b|europe|eu[- ]only|remote\s+eu|европ|germany|poland|spain|france|netherlands|nordics|\buk\b|united kingdom|ireland|portugal|sweden)",
    re.I,
)
_GEO_WORLDWIDE_RE = re.compile(
    r"(?:worldwide|anywhere|work from anywhere|global remote|глобальная удалёнка|из любой точки|любая точка)",
    re.I,
)

_HDR_PART_TIME_RE = re.compile(
    r"(?:part[-_ ]?time|parttime|частичная занятость|неполный день|подработк|2[-–]4\s*часа|3[-–]4\s*часа|4\s*часа в день|10[-–]20\s*(?:hours|hrs)|15[-–]20\s*(?:hours|hrs)|20\s*(?:hours|hrs)\s*(?:per|a|/)\s*week)",
    re.I,
)
_HDR_PROJECT_RE = re.compile(
    r"(?:freelance|фриланс|проектная работа|\bproject\b|временная работа|temporary)",
    re.I,
)
_HDR_CONTRACT_RE = re.compile(
    r"(?:contractor|\bcontract\b|\bb2b\b|контракт|\bгпх\b)",
    re.I,
)
_HDR_FULL_TIME_RE = re.compile(
    r"(?:full[-_ ]?time|fulltime|полный рабочий день|полная занятость)",
    re.I,
)
_BODY_PROJECT_RE = re.compile(
    r"(?:freelance|фриланс|проектная работа|project[- ]based|временная подработка|temporary (?:role|position))",
    re.I,
)
_BODY_CONTRACT_RE = re.compile(
    r"(?:independent contractor|contract (?:role|position)|1099\s+contractor|\bгпх\b)",
    re.I,
)
_BODY_FULL_TIME_RE = re.compile(
    r"(?:5/2|полная занятость|полный рабочий день|full[-_ ]?time|fulltime|40\s*hours(?:\s*per\s*|\s*/\s*)week)",
    re.I,
)
_TITLE_ASYNC_RE = re.compile(
    r"(?:чат[- ]?поддерж|chat support|email support|модератор|модерация)",
    re.I,
)
_BODY_ASYNC_RE = re.compile(
    r"(?:без звонков|только чат|только переписк|чат[- ]?поддерж|поддержка в чатах|обработк\w*\s+тикет|chat support|email support|non[- ]?voice|no phone calls|written support|support tickets|zendesk|intercom|freshdesk)",
    re.I,
)
_FLEX_RE = re.compile(
    r"(?:гибкий график|свободный график|удобный график|вечерн|выходн|сб[-–]вс|flexible hours|flexible schedule|set your own hours|own schedule|choose your (?:own )?(?:hours|shifts)|evening shift|weekends only)",
    re.I,
)
_SHIFTS_RE = re.compile(
    r"(?:сменный график|ночная смена|ночные смены|\b2/2\b|\b3/3\b|night shift|rotating shifts)",
    re.I,
)
_FULL_DAY_RE = re.compile(
    r"(?:5/2|9:00\s*[-–]\s*18:00|с\s*9\s*до\s*18|с\s*10\s*до\s*19|full[-_ ]?time|fulltime)",
    re.I,
)


def _match_geo(text: str) -> str | None:
    if _GEO_US_RE.search(text):
        return "US / Americas"
    if _GEO_RU_RE.search(text):
        return "РФ / СНГ"
    if _GEO_EU_RE.search(text):
        return "EMEA / EU"
    if _GEO_WORLDWIDE_RE.search(text):
        return "Worldwide"
    return None


def detect_geo(raw_geo: str | None, text: str) -> str:
    first_line = (text or "").splitlines()[0][:200] if text else ""
    # Check explicit bracketed/titled restrictions (e.g. "(US-REMOTE)", "(US only)") before accepting Worldwide
    title_match = _match_geo(first_line)
    if title_match and title_match != "Worldwide":
        return title_match

    if raw_geo and raw_geo.strip():
        raw_match = _match_geo(raw_geo)
        if raw_match:
            return raw_match

    if title_match == "Worldwide":
        return "Worldwide"

    body_match = _match_geo((text or "")[:400])
    if body_match:
        return body_match

    if raw_geo and raw_geo.strip() and len(raw_geo.strip()) <= 36:
        return raw_geo.strip()
    return "Локально / Уточнить"


def detect_employment_and_format(
    title: str, description: str, raw_emp: str | None = None
) -> tuple[str, str]:
    header_blob = f"{title} {raw_emp or ''}".lower()
    body_blob = (description or "").lower()

    if _HDR_PART_TIME_RE.search(header_blob) or _HDR_PART_TIME_RE.search(body_blob):
        emp = "part_time"
    elif _HDR_PROJECT_RE.search(header_blob):
        emp = "project"
    elif _HDR_CONTRACT_RE.search(header_blob):
        emp = "contract"
    elif _HDR_FULL_TIME_RE.search(header_blob):
        emp = "full_time"
    elif _BODY_PROJECT_RE.search(body_blob):
        emp = "project"
    elif _BODY_CONTRACT_RE.search(body_blob):
        emp = "contract"
    elif _BODY_FULL_TIME_RE.search(body_blob):
        emp = "full_time"
    else:
        emp = "unknown"

    if _TITLE_ASYNC_RE.search(title or "") or _BODY_ASYNC_RE.search(body_blob):
        fmt = "async_chat"
    elif _FLEX_RE.search(header_blob) or _FLEX_RE.search(body_blob):
        fmt = "flexible"
    elif _SHIFTS_RE.search(header_blob) or _SHIFTS_RE.search(body_blob):
        fmt = "shifts"
    elif _FULL_DAY_RE.search(header_blob) or _FULL_DAY_RE.search(body_blob):
        fmt = "full_day"
    else:
        fmt = "unknown"

    return emp, fmt


def ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)
