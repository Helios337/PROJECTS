"""Turn Livemint HTML into plain paragraphs, then into overlapping chunks."""

import re
from html.parser import HTMLParser

from .config import CHUNK_OVERLAP, CHUNK_SIZE

# Institutions and groups people actually ask about. Longer names are matched first.
KNOWN_TOPICS = (
    "Hindustan Unilever",
    "Adani Enterprises",
    "Adani Ports",
    "Adani Green",
    "Adani Power",
    "Adani Total",
    "Jio Financial",
    "HDFC Bank",
    "ICICI Bank",
    "Axis Bank",
    "IndusInd Bank",
    "Kotak Mahindra",
    "State Bank of India",
    "Bank of Baroda",
    "Asian Paints",
    "Hero MotoCorp",
    "Bajaj Finance",
    "Bajaj Finserv",
    "Larsen & Toubro",
    "Coal India",
    "Air India",
    "PB Fintech",
    "Policybazaar",
    "Eternal",
    "Lenskart",
    "Reliance",
    "Adani",
    "Infosys",
    "Tata",
    "Mahindra",
    "Maruti",
    "Bharti",
    "Airtel",
    "Wipro",
    "HCLTech",
    "Vedanta",
    "Godrej",
    "Eicher",
    "Titan",
    "Nestle",
    "Britannia",
    "UltraTech",
    "Swiggy",
    "Zomato",
    "Paytm",
    "Nykaa",
    "Meesho",
    "PhonePe",
    "IndiGo",
    "SpiceJet",
    "IRCTC",
    "ONGC",
    "NTPC",
    "ITC",
    "SBI",
    "RBI",
    "SEBI",
    "HDFC",
    "ICICI",
    "LIC",
    "Jio",
    "TCS",
    "DLF",
    "HAL",
    "BEL",
    "PNB",
    "Ola",
)

_DROP = (
    re.compile(r"^also read\b", re.I),
    re.compile(r"^read more\b", re.I),
    re.compile(r"catch all the business news", re.I),
    re.compile(r"download the mint", re.I),
    re.compile(r"\bmint app\b", re.I),
    re.compile(r"^subscribe to\b", re.I),
    re.compile(r"^click here\b", re.I),
    re.compile(r"^follow (us|mint|live ?mint)\b", re.I),
    re.compile(r"views and opinions expressed", re.I),
    re.compile(r"^photo:\s", re.I),
    re.compile(r"^image:\s", re.I),
    re.compile(r"^advertisement$", re.I),
    re.compile(r"^live updates?:", re.I),
)

_BLOCKED_PATHS = (
    "/brand-stories",
    "/brand-post",
    "/sponsored-post",
    "/listing/",
    "/fullstory/",
    "/quick-reads",
    "/videos/",
    "/photos/",
    "/web-stories",
    "/hindi/",
    "/s/",
    "/native-content",
)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "noscript"}:
            self.skip += 1
        if tag in {"p", "br", "li", "h2", "h3", "h4", "blockquote", "div"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self.skip:
            self.skip -= 1
        if tag in {"p", "li", "h2", "h3", "h4", "blockquote"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.skip == 0:
            self.parts.append(data)


def html_to_text(raw: str) -> str:
    parser = _TextExtractor()
    parser.feed(raw or "")
    parser.close()
    return clean_whitespace("".join(parser.parts))


def clean_whitespace(text: str) -> str:
    text = text.replace("\xa0", " ").replace("\u200b", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def is_boilerplate(paragraph: str) -> bool:
    stripped = paragraph.strip()
    if len(stripped) < 20:
        return True
    return any(pattern.search(stripped) for pattern in _DROP)


def path_allowed(path: str) -> bool:
    lowered = path.lower()
    return not any(piece in lowered for piece in _BLOCKED_PATHS)


def paragraphs_from_item(item: dict) -> list[str]:
    found: list[str] = []
    intro = html_to_text(str(item.get("introBody") or ""))
    if intro and not is_boilerplate(intro):
        found.append(intro)
    for element in item.get("listElement") or []:
        if not isinstance(element, dict):
            continue
        if element.get("type") not in (None, "", "paragraph"):
            continue
        paragraph = element.get("paragraph") or {}
        body = paragraph.get("body") if isinstance(paragraph, dict) else ""
        text = html_to_text(str(body or ""))
        if not text or is_boilerplate(text):
            continue
        if found and (text == found[-1] or text in found[-1] or found[-1] in text):
            if len(text) > len(found[-1]):
                found[-1] = text
            continue
        found.append(text)
    if found and intro and found[0] == intro and len(found) > 1 and intro in found[1]:
        found = found[1:]
    return found


def article_plain_text(item: dict) -> str:
    return clean_whitespace("\n\n".join(paragraphs_from_item(item)))


def chunk_text(text: str, size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> list[str]:
    text = clean_whitespace(text)
    if not text:
        return []
    if len(text) <= size:
        return [text]
    units: list[str] = []
    for paragraph in re.split(r"\n+", text):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        if len(paragraph) <= size:
            units.append(paragraph)
        else:
            units.extend(_split_long(paragraph, size))
    chunks: list[str] = []
    buf = ""
    for unit in units:
        if not buf:
            buf = unit
            continue
        if len(buf) + 1 + len(unit) <= size:
            buf = f"{buf}\n{unit}"
            continue
        chunks.append(buf)
        tail = buf[-overlap:].lstrip()
        joined = f"{tail}\n{unit}".strip()
        buf = unit if len(joined) > size + overlap else joined
    if buf:
        chunks.append(buf)
    if len(chunks) >= 2 and len(chunks[-1]) < 180:
        chunks[-2] = f"{chunks[-2]}\n{chunks[-1]}"
        chunks.pop()
    return [chunk for chunk in chunks if chunk.strip()]


def _split_long(paragraph: str, size: int) -> list[str]:
    sentences = re.split(r"(?<=[.!?])\s+", paragraph)
    pieces: list[str] = []
    buf = ""
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        if len(sentence) > size:
            if buf:
                pieces.append(buf)
                buf = ""
            for start in range(0, len(sentence), size):
                pieces.append(sentence[start : start + size])
            continue
        if buf and len(buf) + 1 + len(sentence) > size:
            pieces.append(buf)
            buf = sentence
        else:
            buf = f"{buf} {sentence}".strip()
    if buf:
        pieces.append(buf)
    return pieces


def find_topics(title: str, text: str, extra_names: list[str]) -> list[str]:
    blob = f"{title}\n{text[:5000]}"
    found: list[str] = []
    seen: set[str] = set()
    names = [*extra_names, *KNOWN_TOPICS]
    for name in sorted(names, key=len, reverse=True):
        cleaned = re.sub(r"\s+", " ", name).strip(" .,-")
        if len(cleaned) < 2:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        if re.search(rf"(?<!\w){re.escape(key)}(?!\w)", blob, flags=re.I):
            found.append(cleaned)
            seen.add(key)
        if len(found) >= 24:
            break
    return found


def topic_blob(topics: list[str]) -> str:
    lowered = [topic.lower() for topic in topics if topic.strip()]
    if not lowered:
        return ""
    return "|" + "|".join(dict.fromkeys(lowered)) + "|"
