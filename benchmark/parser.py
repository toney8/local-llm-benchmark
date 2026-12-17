"""Turn a model's free-form answer into one record per day. No LLM involved."""
from __future__ import annotations

import csv
import datetime as dt
import re
import unicodedata
from dataclasses import dataclass, field

FIELDS = ("date", "weekday", "route", "drive", "plan", "lodging")
HEADERS = {
    "date": ("日期", "date"), "weekday": ("星期", "周几", "weekday", "day of week", "day"),
    "route": ("出发地", "路线", "目的地", "from", "route", "行程路线", "origin", "destination", "起点", "终点", "起止", "行程", "→", "->"),
    "drive": ("车程", "驾驶", "drive", "driving"),
    "plan": ("安排", "活动", "plan", "activit", "行程内容"),
    "lodging": ("住宿", "stay", "lodging", "accommodation", "overnight"),
}
_MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_WEEKDAYS_EN = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_NUM_ZH = {"半": 0.5, "一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8}
_DATE = re.compile(
    r"(?:(?P<y>20\d\d)\s*[-/.年]\s*)?(?P<m>\d{1,2})\s*[-/.月]\s*(?P<d>\d{1,2})(?!\d)\s*日?"
    r"|(?P<mon>Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?", re.I)
_WEEKDAY = re.compile(r"(?:周|星期|礼拜)\s*([一二三四五六日天])|\b(Mon|Tue|Wed|Thu|Fri|Sat|Sun)(?:day|s|sday|nesday|rs|rsday|urday)?\b", re.I)   # not "Monument"


@dataclass
class Day:
    date: dt.date | None
    weekday: int | None
    route: str
    drive: str
    plan: str
    lodging: str
    raw: str
    missing: list[str] = field(default_factory=list)


def parse_date(text: str) -> dt.date | None:
    m = _DATE.search(text)
    if not m:
        return None
    month = _MONTHS[m["mon"][:3].lower()] if m["mon"] else int(m["m"])
    day = int(m["d2"] or m["d"])
    year = int(m["y"]) if m["y"] else (2026 if month >= 7 else 2027)
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def parse_weekday(text: str, bare: bool = False) -> int | None:
    m = _WEEKDAY.search(text)
    if m:
        return min("一二三四五六日".find(m[1].replace("天", "日")), 6) if m[1] else _WEEKDAYS_EN.index(m[2].lower())
    text = text.strip(" *")
    if bare and text in "一二三四五六日天" and len(text) == 1:
        return "一二三四五六日".find(text.replace("天", "日"))
    return None


_N = r"(\d+(?:\.\d+)?|[半一两二三四五六七八])"
_RANGE = rf"{_N}(?:\s*(?:-|–|—|~|～|至|到|to)\s*{_N})?"
_HOURS = re.compile(
    rf"{_RANGE}\s*(?:个)?(?P<half>半)?\s*(?:小时|小時|钟头|hours?|hrs?|h)(?![a-z])(?P<half2>半)?"
    rf"(?:\s*(?:and|又|零)?\s*(\d{{1,2}})\s*(?:分钟?|minutes?|mins?|m)(?![a-z]))?"
    rf"(?:\s*(?:-|–|—|~|～|至|到|to)\s*{_N}\s*(?:小时|hours?|hrs?|h)(?![a-z])(?:\s*(\d{{1,2}})\s*(?:分钟?|minutes?|mins?|m)(?![a-z]))?)?",
    re.I)
_MINUTES = re.compile(rf"{_RANGE}\s*(?:分钟|分|minutes?|mins?)(?![a-z])", re.I)


def _num(text: str) -> float:
    return _NUM_ZH[text] if text in _NUM_ZH else float(text)


def parse_minutes(text: str) -> float | None:
    """Claimed driving minutes; ranges give their midpoint; "2 h + 1.5 h" adds up."""
    clean = re.sub(r"\*+|`", "", text)
    if re.search(r"[（(]", clean):
        head = re.split(r"[（(]", clean, maxsplit=1)[0]
        legs = re.sub(r"[（(][^）)]*[）)]", "", clean)
        if re.search(r"(?:时|h|m|分|分钟)\s*[+＋]", legs):
            clean = legs   # "3h30m（A→B）+ 5h20m（B→C）"
        elif _HOURS.search(head) or _MINUTES.search(head):
            clean = head   # parentheses hold distances, notes or a breakdown
    # an explicit total wins over the parts it sums up
    total = re.search(r"(?:共计|合计|总计|共|total(?:ing)?:?)\s*(?:约|about|~)?\s*(.+)", clean, re.I)
    if total and _HOURS.search(total[1]):
        clean = total[1]
    spans, values = [], []
    for m in _HOURS.finditer(clean):
        low, high = _num(m[1]), _num(m[2]) if m[2] else None
        half = 0.5 if (m["half"] or m["half2"]) else 0.0
        low_min = (low + (half if high is None else 0)) * 60 + (float(m[5]) if m[5] and high is None else 0)
        high_min = None if high is None else (high + half) * 60 + float(m[5] or 0)
        if m[6]:
            high_min = _num(m[6]) * 60 + float(m[7] or 0)
        values.append(low_min if high_min is None else (low_min + high_min) / 2)
        spans.append(m.span())
        if not re.match(r"\s*[+＋]", clean[m.end():]):
            break
    if values:
        return sum(values)
    m = _MINUTES.search(clean)
    if m:
        low = _num(m[1])
        return (low + _num(m[2])) / 2 if m[2] else low
    if re.fullmatch(r"\s*(?:约|~)?\s*0(?:\s*(?:小时|h|hours?))?\s*", clean):
        return 0.0
    return None


def _split(line: str, sep: str) -> list[str]:
    if sep == "|":
        return [c.strip() for c in line.strip().strip("|").replace("｜", "|").split("|")]
    if sep == ",":
        return [c.strip() for c in next(csv.reader([line]))]
    if sep == "\t":
        return [c.strip() for c in line.split("\t")]
    return [c.strip() for c in re.split(r"\s{2,}", line.strip())]


def _header_map(cells: list[str]) -> dict[str, int]:
    found: dict[str, int] = {}
    for i, cell in enumerate(cells):
        low = cell.lower().strip(" *")
        for name in FIELDS:
            if name not in found and any(h in low for h in HEADERS[name]):
                found[name] = i
                break
    if len(cells) == len(FIELDS) and 4 <= len(found) < len(FIELDS):
        # six columns in the requested order, one heading worded differently
        if all(FIELDS[i] == name for name, i in found.items()):
            return {name: i for i, name in enumerate(FIELDS)}
    return found


def _clean(cell: str) -> str:
    return re.sub(r"<br\s*/?>", "；", re.sub(r"\*\*|`", "", cell)).strip()


def _row_to_day(cells: list[str], columns: dict[str, int], raw: str) -> Day | None:
    n = max(columns.values()) + 1
    if columns.get("date") == 0 and re.fullmatch(r"\d{1,2}", cells[0]) and len(cells) > 1 and parse_date(cells[1]):
        cells = cells[1:]   # a day counter whose heading ran together with the date's
    if columns.get("date") == 0 and columns.get("weekday") == 1 and len(cells) == n - 1 and parse_date(cells[0]) \
            and parse_weekday(cells[0]) is not None and parse_weekday(cells[1], bare=True) is None:
        cells = [cells[0], cells[0], *cells[1:]]   # "12/21 周一" written into the date column alone
    if len(cells) > n:   # an unquoted separator inside the plan text
        k, extra = columns.get("plan", n - 2), len(cells) - n
        cells = cells[:k] + [", ".join(cells[k:k + extra + 1])] + cells[k + extra + 1:]
    get = {f: _clean(cells[i]) if (i := columns.get(f)) is not None and i < len(cells) else "" for f in FIELDS}
    date = parse_date(get["date"])
    weekday = parse_weekday(get["weekday"], bare=True)
    if weekday is None:
        weekday = parse_weekday(get["date"])
    if date is None and not re.search(r"\d", get["date"]):
        return None
    missing = [f for f in FIELDS if not get[f] and not (f == "weekday" and weekday is not None)]
    return Day(date, weekday, get["route"], get["drive"], get["plan"], get["lodging"], raw, missing)


def _width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


_DRIVE_CELL = re.compile(rf"(?:^|(?<=[\s）]))(?:往返|本地\s?)?(?:约|大约|~|about)?\s*[<＜]?\s*(?:{_HOURS.pattern})(?:总计)?(?=\s|$)", re.I)


def _refill(cells: list[str], header: str, columns: dict[str, int]) -> list[str]:
    """Space-aligned tables: a cell as wide as its column leaves one space before the next cell.

    The drive time marks its own edges. A plan running into the lodging is split at the last space
    next to a Chinese character, or else at the space closest to where the plan column ends.
    """
    n, cells = max(columns.values()) + 1, list(cells)
    drive, plan = columns.get("drive"), columns.get("plan")
    if drive is None or plan != drive + 1 or plan != n - 2:
        return cells
    for i in (drive - 1, drive):
        m = _DRIVE_CELL.search(cells[i]) if len(cells) < n and i < len(cells) else None
        if m:
            parts = [cells[i][:m.start()].strip(), m[0].strip(), cells[i][m.end():].strip()]
            cells[i:i + 1] = [part for part in parts if part]
    if len(cells) != n - 1 or not (_DRIVE_CELL.fullmatch(cells[drive]) or re.fullmatch(r"\S{1,8}", cells[drive])):
        return cells   # the drive cell is a duration or a short remark such as "园区短途"
    text = cells[plan]
    bare = re.sub(r"[（(][^）)]*[）)]", lambda m: "_" * len(m[0]), text)
    cuts = [m.start() for m in re.finditer(r"(?<=[\u3000-\u9fff\uff00-\uffef]) (?![_/])|(?<![/]) (?=[\u4e00-\u9fff])", bare)]
    if cuts and not re.search("[，。；、]", bare[cuts[-1]:]):
        cut = cuts[-1]
    else:
        starts = [_width(header.strip()[:m.end()]) for m in re.finditer(r"\s{2,}", header.strip())]
        width = starts[-1] - starts[-2] if len(starts) == n - 1 else 0
        near = [(abs(_width(text[:m.start()]) + 1 - width), m.start()) for m in re.finditer(" ", text)
                if width and _width(text[:m.start()]) + 4 >= width]
        if not near:
            return cells
        cut = min(near)[1]
    cells[plan:] = [text[:cut], text[cut + 1:]]
    return cells


def _tables(text: str) -> list[list[Day]]:
    found: list[list[Day]] = []
    lines = text.splitlines()
    for sep, test in (("|", "|"), ("\t", "\t"), (",", ","), ("  ", "  ")):
        columns: dict[str, int] | None = None
        heading = ""
        days: list[Day] = []
        for line in lines + [""]:
            probe = line.replace("｜", "|")
            cells = _split(probe, sep) if test in probe else []
            if sep == "  " and heading and len(cells) >= 3 and parse_date(cells[0]):
                cells = _refill(cells, heading, columns or {})
            if sep == "  " and days and re.match(r"\s{4,}\S", line) and not parse_date(line.strip()[:12]):
                days[-1].plan += " " + line.strip()   # a wrapped cell of the row above
                continue
            if len(cells) >= 4:
                header = _header_map(cells)
                if len(header) >= 4 and not parse_date(cells[0]):
                    if days:
                        found.append(days)
                    columns, days, heading = header, [], line
                    continue
                if re.fullmatch(r"[\s|:\-–—=+]*", line):
                    continue
                if columns is None and parse_date(cells[0]) and len(cells) >= 5:
                    has_weekday = parse_weekday(cells[1], bare=True) is not None
                    order = FIELDS if has_weekday else [f for f in FIELDS if f != "weekday"]
                    columns = {f: i for i, f in enumerate(order) if i < len(cells)}
                if columns:
                    day = _row_to_day(cells, columns, line)
                    if day:
                        days.append(day)
        if days:
            found.append(days)
    return found


_LABELS = {"route": r"(?:出发地\s*(?:→|->|-|至|到|/)?\s*目的地|路线|From\s*(?:→|->|/|to)\s*to|Route)",
           "drive": r"(?:大致)?(?:车程|驾驶时间)|(?:Approx(?:imate|\.)?\s*)?Driv(?:e|ing)(?:\s*time)?",
           "plan": r"(?:主要)?(?:安排|活动)|(?:Main\s*)?(?:Plans?|Activities)",
           "lodging": r"住宿(?:地点)?|(?:Where to )?Stay|Lodging|Overnight"}


_LODGING = re.compile(r"(?:住宿在|入住|夜宿|晚宿|[，,。；;、\s]住(?!宿))\s*([^，,。；;（(]+)|(?:^|[，,。；;]|到\s*)\s*([^，,。；;到]+?)\s*住宿")


def _unlabelled(head: str) -> dict[str, str]:
    """"A → B（约 2 小时）。安排…，住 B" holds the route, the drive, the plan and the lodging in one line."""
    drive = _HOURS.search(head) or _MINUTES.search(head)
    if not drive:
        return {}
    opening = max(head.rfind("（", 0, drive.start()), head.rfind("(", 0, drive.start()))
    closing = re.search(r"[）)]", head[drive.end():]) if opening >= 0 else None
    cut = opening if closing else drive.start()
    rest = head[drive.end() + (closing.end() if closing else 0):]
    found = {"route": re.sub(r"[\s，,:：]*(?:约|大约|~|about)?\s*$", "", head[:cut]), "drive": drive[0]}
    lodging = _LODGING.search(rest)
    if lodging:
        found["lodging"] = (lodging[1] or lodging[2]).strip()
        rest = rest[:lodging.start()] + rest[lodging.end():]
    plan = rest.strip(" ，,。；;.:：")
    if plan:
        found["plan"] = plan
    return found


def _blocks(text: str) -> list[Day]:
    """Day-by-day prose with labelled lines ("12/21 周一" followed by "车程：…")."""
    days: list[Day] = []
    current: dict[str, str] | None = None

    def flush() -> None:
        if current and "→" in current.get("route", "").replace("->", "→") and not current.get("drive"):
            current.update({k: v for k, v in _unlabelled(current["route"]).items() if k == "route" or not current.get(k)})
        if current and (current.get("route") or current.get("drive")):
            head = current["head"]
            route = current.get("route", "")
            missing = [f for f in ("route", "drive", "plan", "lodging") if not current.get(f)]
            weekday = parse_weekday(head)
            if weekday is None:
                missing.append("weekday")
            days.append(Day(parse_date(head), weekday, route, current.get("drive", ""),
                            current.get("plan", ""), current.get("lodging", ""), current["raw"], missing))

    for line in text.splitlines():
        stripped = re.sub(r"^[\s#>*•\-]+|\*\*", "", line).strip()
        first = _DRIVE_CELL.match(re.sub(r"[,，]", " ", stripped))
        m = None if first else _DATE.search(stripped[:24])   # "2.5h" is not 2 May
        if m and (m.start() <= 8) and not any(re.match(rf"(?:{p})\s*[:：]", stripped, re.I) for p in _LABELS.values()):
            flush()
            current = {"head": stripped[:60], "raw": line}
            rest = stripped[m.end():]
            if re.search(r"→|->|➜|—>", rest):
                current["route"] = re.sub(r"^[\s，,:：()（）|]*(?:(?:周|星期)[一二三四五六日天]|\w{3,9}day|Mon|Tue|Wed|Thu|Fri|Sat|Sun)?[\s，,:：()（）|]*", "", rest)
            continue
        if current is None:
            continue
        current["raw"] += "\n" + line
        if first and not current.get("drive"):
            # "2.5h, plan …, 晚宿 …" on the line below "12/21 周一 A → B"
            rest = stripped[first.end():].strip(" ,，")
            current["drive"], lodging = first[0].strip(), _LODGING.search(rest)
            if lodging:
                current["lodging"] = (lodging[1] or lodging[2]).strip()
                rest = rest[:lodging.start()].strip(" ,，")
            if rest:
                current["plan"] = rest
        for name, pattern in _LABELS.items():
            for hit in re.finditer(rf"(?:{pattern})\s*[:：]\s*([^；;\n]+(?:[；;](?!\s*(?:{'|'.join(_LABELS.values())})\s*[:：])[^；;\n]+)*)", stripped, re.I):
                current.setdefault(name, hit[1].strip())
    flush()
    return days


_LOOSE = re.compile(rf"^\W*(?P<date>(?:{_DATE.pattern}))\s*[（(]?\s*(?P<weekday>(?:周|星期)[一二三四五六日天]|(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*)[）)]?\s+(?P<rest>.+)$", re.I)


def _loose_rows(text: str) -> list[list[Day]]:
    """Rows whose columns are separated by single spaces: date, weekday, route, duration, the rest."""
    days = []
    for line in text.splitlines():
        # "Day 1, Mon 12/21 (Christmas Eve): LA → ..." becomes "12/21 Mon LA → ..."
        plain = re.sub(r"^\W*(?:Day\s*\d+|第\s*\d+\s*天)\W*", "", line.strip(), flags=re.I)
        plain = re.sub(rf"^((?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*|(?:周|星期)[一二三四五六日天])\W{{1,3}}({_DATE.pattern})(?:\s*\([^)]*\))?\s*[:：]?",
                       r"\2 \1 ", plain, flags=re.I)
        m = _LOOSE.match(plain)
        if not m:
            continue
        rest = m["rest"]
        if re.match(rf"(?:到|至|to|[-–—~～])\s*{_DATE.pattern}", rest, re.I):
            continue   # a title naming the whole trip, "12/21 周一 到 1/3 周日 …"
        drive = _HOURS.search(rest) or _MINUTES.search(rest) or re.search(r"无(?:需)?(?:车程|驾驶|开车)|不开车|no driv\w+", rest, re.I)
        if not drive:
            continue
        after = rest[drive.end():].strip()
        labelled = re.search(r"(?:住宿(?:地点)?|Stay|Lodging|Overnight)\s*[:：]\s*(.+)$", after, re.I) \
            or re.search(r"(?<=[。；;，,\s])住(?!宿)\s*([^。；;，,]+)$", after)
        if labelled:
            plan, lodging = after[:labelled.start()].strip(), labelled[1].strip()
        else:
            tail = after.split()
            plan, lodging = " ".join(tail[:-1]), tail[-1] if tail else ""
        route = re.sub(r"[\s,，:：]*(?:约|大约|~|about|approx\.?)?\s*$", "", rest[:drive.start()], flags=re.I).strip()
        missing = [n for n, v in (("route", route), ("plan", plan), ("lodging", lodging)) if not v]
        days.append(Day(parse_date(m["date"]), parse_weekday(m["weekday"]), route, drive[0], plan, lodging, line, missing))
    return [days] if days else []


def _split_restarts(days: list[Day]) -> list[list[Day]]:
    """An answer may hold several versions of the plan; a date that goes back starts a new one."""
    parts: list[list[Day]] = [[]]
    for day in days:
        if parts[-1] and day.date and parts[-1][-1].date and day.date < parts[-1][-1].date:
            parts.append([])
        parts[-1].append(day)
    return parts


def parse_itinerary(text: str) -> list[Day]:
    """The table with the most days wins, the first one on a tie; labelled day blocks are the fallback."""
    # the comma inside "Dec 21, 2026" must not split a CSV row
    text = re.sub(r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2}), (20\d\d)", r"\1 \2", text)
    # LaTeX arrows: "A $\\to$ B"
    text = re.sub(r"\$?\s*\\(?:to|rightarrow|longrightarrow|Rightarrow)\b\s*\$?", " → ", text)
    candidates = [part for table in _tables(text) for part in _split_restarts(table)]
    candidates += [part for table in _loose_rows(text) for part in _split_restarts(table)]

    def dated(days: list[Day]) -> int:
        return sum(d.date is not None for d in days)

    best = max(candidates, key=lambda d: (dated(d), -len(d)), default=[])
    if dated(best) < 5:
        blocks = max(_split_restarts(_blocks(text)), key=dated)
        if dated(blocks) > dated(best):
            return blocks
    return best
