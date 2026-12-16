"""
agent_tools_extra.py

A big toolbox of plain Python functions wrapped with @tool. No agent loop in here.
These ADD to the 9 tools from tools.py (time, calculator, web_search, fetch_webpage,
list_files, read_file, write_file, query_database, send_email). Those are not repeated.

Heavy libraries are imported INSIDE each function (a "lazy import"), so this file
loads fine even if you haven't installed everything. You only install what you use.
"""
import base64
import hashlib
import imaplib
import ipaddress
import json
import os
import platform
import random
import re
import secrets
import smtplib
import socket
import sqlite3
import string
import subprocess
import sys
import webbrowser
from datetime import datetime, timedelta
from email import message_from_bytes
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse

import requests
from langchain_core.tools import tool

MAX_CHARS = 5000
HEADERS = {"User-Agent": "Mozilla/5.0 (agent-tools)"}
DB_PATH = "app.db"

WORKSPACE = Path(os.environ.get("AGENT_TOOLS_WORKSPACE", "agent_workspace")).resolve()
WORKSPACE.mkdir(parents= True,exist_ok=True)

# =====================================================================
# Shared helpers (not tools, the model never sees these)
# =====================================================================
def _clip(text, limit: int = MAX_CHARS) -> str:
    """Cut long text so we never flood the model's context window."""
    text = str(text)
    if len(text) > limit:
        return text[:limit] + f"\n...[cut off, {len(text) - limit} more characters]"
    return text


def _safe_path(relative: str) -> Path:
    """Resolve a path and refuse anything outside the workspace folder."""
    path = (WORKSPACE / relative).resolve()
    if not path.is_relative_to(WORKSPACE):
        raise ValueError("Path is outside the workspace")
    return path


def _is_public_url(url: str) -> bool:
    """Block localhost / private network addresses (SSRF protection, basic)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        ip = ipaddress.ip_address(socket.gethostbyname(parsed.hostname))
    except Exception:
        return False
    return not (ip.is_private or ip.is_loopback or ip.is_link_local)


_approval_handler = None

def set_approval_handler(fn):
    """fn(description: str) -> bool"""
    global _approval_handler
    _approval_handler = fn

def _approve(description):
    if _approval_handler:
        return _approval_handler(description)
    print(f"\nThe agent wants to: {description}")
    return input("Allow? (y/n): ").strip().lower() == "y"


# =====================================================================
# 1. DATE, MATH AND SMALL UTILITIES
# =====================================================================
@tool
def add_days(date: str, days: int) -> str:
    """Add or subtract a whole number of calendar days from a date. Provide the date in YYYY-MM-DD format; the result includes the weekday and resulting date, and invalid dates return an error message."""
    try:
        result = datetime.strptime(date, "%Y-%m-%d") + timedelta(days=days)
        return result.strftime("%A, %Y-%m-%d")
    except ValueError as e:
        return f"Error: {e}"


@tool
def days_between(start: str, end: str) -> str:
    """Calculate the signed number of calendar days from the start date to the end date. Both dates must use YYYY-MM-DD format; the result is negative when the end date precedes the start date."""
    try:
        a = datetime.strptime(start, "%Y-%m-%d")
        b = datetime.strptime(end, "%Y-%m-%d")
        return f"{(b - a).days} days"
    except ValueError as e:
        return f"Error: {e}"


_UNITS = {
    "length": {"m": 1, "km": 1000, "cm": 0.01, "mm": 0.001, "mile": 1609.344, "ft": 0.3048, "inch": 0.0254},
    "mass": {"kg": 1, "g": 0.001, "lb": 0.45359237, "oz": 0.028349523},
    "volume": {"l": 1, "ml": 0.001, "gal": 3.785411784},
}


@tool
def convert_units(value: float, from_unit: str, to_unit: str) -> str:
    """Convert a numeric value between compatible units of length, mass, volume, or temperature. Use the supported unit abbreviations documented in the tool description; incompatible or unknown units return an error instead of a conversion."""
    f, t = from_unit.lower(), to_unit.lower()
    if f in ("c", "f", "k") and t in ("c", "f", "k"):
        c = value if f == "c" else (value - 32) * 5 / 9 if f == "f" else value - 273.15
        out = c if t == "c" else c * 9 / 5 + 32 if t == "f" else c + 273.15
        return f"{value} {f.upper()} = {out:.2f} {t.upper()}"
    for group in _UNITS.values():
        if f in group and t in group:
            return f"{value} {f} = {value * group[f] / group[t]:.6g} {t}"
    return "Error: unknown or incompatible units."


@tool
def random_number(low: int, high: int) -> str:
    """Generate a uniformly selected integer in the inclusive range from low to high. Supply integer bounds with low less than or equal to high; the returned value is formatted as text."""
    return str(random.randint(low, high))


@tool
def generate_password(length: int = 16) -> str:
    """Generate a cryptographically secure random password using letters, digits, and approved symbols. The requested length is clamped to the supported range of 8 to 64 characters, and the password is returned as plain text."""
    length = max(8, min(length, 64))
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_"
    return "".join(secrets.choice(alphabet) for _ in range(length))


@tool
def hash_text(text: str, algorithm: str = "sha256") -> str:
    """Compute a one-way hexadecimal digest for the supplied text using SHA-256 by default, or SHA-1, MD5, or SHA-512 when explicitly requested. Hashing is not encryption and cannot be reversed to recover the original text."""
    if algorithm not in ("sha256", "sha1", "md5", "sha512"):
        return "Error: algorithm must be sha256, sha1, md5 or sha512."
    return hashlib.new(algorithm, text.encode()).hexdigest()


@tool
def base64_convert(text: str, action: str) -> str:
    """Encode text as Base64 or decode Base64 text back to text. Set action to exactly encode or decode; invalid actions or malformed input return an error message."""
    try:
        if action == "encode":
            return base64.b64encode(text.encode()).decode()
        if action == "decode":
            return base64.b64decode(text.encode()).decode()
        return "Error: action must be 'encode' or 'decode'."
    except Exception as e:
        return f"Error: {e}"


# =====================================================================
# 2. TEXT AND DATA PARSING
# =====================================================================
@tool
def regex_extract(pattern: str, text: str) -> str:
    """Apply a Python regular-expression pattern to the supplied text and return up to 50 matches as JSON. Invalid regular-expression syntax is reported as an error; use a pattern appropriate to the desired match groups."""
    try:
        matches = re.findall(pattern, text)[:50]
        return json.dumps(matches) if matches else "No matches."
    except re.error as e:
        return f"Invalid pattern: {e}"


@tool
def word_count(text: str) -> str:
    """Measure the supplied text and return its character count, whitespace-delimited word count, and line count. The tool analyzes text only and does not modify or summarize it."""
    return f"{len(text)} characters, {len(text.split())} words, {len(text.splitlines())} lines"


@tool
def json_query(json_text: str, path: str) -> str:
    """Parse a JSON document and retrieve a nested value using a dot-separated path, such as users.0.name; numeric path components select list positions. The selected value is returned as formatted JSON, or an error is returned for invalid JSON or a path that does not exist."""
    try:
        node = json.loads(json_text)
        for part in path.split("."):
            node = node[int(part)] if isinstance(node, list) else node[part]
        return _clip(json.dumps(node, indent=2))
    except Exception as e:
        return f"Error: {e}"


# =====================================================================
# 3. WEB AND ONLINE SERVICES (all free, no API key)
# =====================================================================
@tool
def http_request(method: str, url: str, json_body: str = "", headers_json: str = "") -> str:
    """Send an HTTP request to a public HTTP or HTTPS URL using GET, POST, PUT, PATCH, or DELETE. Provide optional request-body and header values as JSON text; every non-GET request requires user approval, and the response status and body are returned with output length capped."""
    method = method.upper()
    if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
        return "Error: unsupported method."
    if not _is_public_url(url):
        return "Error: only public http(s) URLs are allowed."
    if method != "GET" and not _approve(f"send a {method} request to {url}"):
        return "The user declined. Nothing was sent."
    try:
        headers = {**HEADERS, **(json.loads(headers_json) if headers_json else {})}
        body = json.loads(json_body) if json_body else None
        resp = requests.request(method, url, json=body, headers=headers, timeout=15)
        return _clip(f"Status {resp.status_code}\n{resp.text}")
    except Exception as e:
        return f"Request failed: {e}"


@tool
def extract_links(url: str) -> str:
    """Fetch a public HTTP or HTTPS web page and return up to 40 distinct links, resolving relative links against the page URL. This performs a network read and does not interact with page controls."""
    if not _is_public_url(url):
        return "Error: only public http(s) URLs are allowed."
    try:
        from bs4 import BeautifulSoup
        resp = requests.get(url, headers=HEADERS, timeout=10)
        soup = BeautifulSoup(resp.text, "html.parser")
        links = {urljoin(url, a["href"]) for a in soup.find_all("a", href=True)}
        return "\n".join(sorted(links)[:40]) or "No links found."
    except Exception as e:
        return f"Error: {e}"


@tool
def download_file(url: str, filename: str) -> str:
    """Download a file from a public HTTP or HTTPS URL into the agent workspace under the requested relative filename. Downloads larger than 20 MB are rejected and removed; the result reports the saved byte count or an error."""
    if not _is_public_url(url):
        return "Error: only public http(s) URLs are allowed."
    try:
        target = _safe_path(filename)
        size = 0
        with requests.get(url, headers=HEADERS, stream=True, timeout=15) as resp:
            resp.raise_for_status()
            with open(target, "wb") as f:
                for chunk in resp.iter_content(8192):
                    size += len(chunk)
                    if size > 20 * 1024 * 1024:
                        target.unlink(missing_ok=True)
                        return "Error: file is larger than 20 MB."
                    f.write(chunk)
        return f"Saved {size} bytes to {filename}"
    except Exception as e:
        return f"Error: {e}"


@tool
def wikipedia_summary(topic: str) -> str:
    """Retrieve the concise introductory extract for a topic from the English Wikipedia summary API. The result includes the article title and summary, or indicates when no article is found."""
    try:
        url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(topic.replace(' ', '_'))}"
        resp = requests.get(url, headers=HEADERS, timeout=10)
        if resp.status_code == 404:
            return "No Wikipedia article found for that topic."
        resp.raise_for_status()
        data = resp.json()
        return _clip(f"{data['title']}: {data.get('extract', '')}")
    except Exception as e:
        return f"Error: {e}"


@tool
def get_weather(city: str) -> str:
    """Look up a city using Open-Meteo and return its current temperature, wind speed, and precipitation. City names are resolved to the first matching location; an unresolved city or service failure is reported."""
    try:
        geo = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city, "count": 1}, timeout=10,
        ).json()
        if not geo.get("results"):
            return "City not found."
        place = geo["results"][0]
        now = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": place["latitude"], "longitude": place["longitude"],
                "current": "temperature_2m,wind_speed_10m,precipitation",
            },
            timeout=10,
        ).json()["current"]
        return (f"{place['name']}, {place.get('country', '')}: {now['temperature_2m']} C, "
                f"wind {now['wind_speed_10m']} km/h, rain {now['precipitation']} mm")
    except Exception as e:
        return f"Error: {e}"


@tool
def exchange_rate(amount: float, from_currency: str, to_currency: str) -> str:
    """Convert an amount between ISO currency codes using the latest available rate from the public exchange-rate service. Provide source and target currency codes; the result includes the converted amount and rate, which may not represent a guaranteed transaction quote."""
    try:
        data = requests.get(
            f"https://open.er-api.com/v6/latest/{from_currency.upper()}", timeout=10
        ).json()
        rate = data["rates"][to_currency.upper()]
        return f"{amount} {from_currency.upper()} = {amount * rate:,.2f} {to_currency.upper()} (rate {rate})"
    except Exception as e:
        return f"Error: {e}"


@tool
def read_rss(url: str, limit: int = 5) -> str:
    """Read up to the requested number of recent entries from an RSS or Atom feed and return each item?s title and link. The tool fetches the feed over the network and reports when no entries are available."""
    try:
        import feedparser
        feed = feedparser.parse(url)
        items = [f"{e.title}\n{e.link}" for e in feed.entries[:limit]]
        return "\n\n".join(items) or "No items found."
    except Exception as e:
        return f"Error: {e}"


@tool
def youtube_transcript(video: str) -> str:
    """Retrieve and combine the available spoken transcript for a YouTube video. Provide either a video URL containing a recognizable video ID or the 11-character ID; returned transcript text is capped to protect context size."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
        match = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", video)
        video_id = match.group(1) if match else video
        snippets = YouTubeTranscriptApi().fetch(video_id)
        return _clip(" ".join(s.text for s in snippets), 8000)
    except Exception as e:
        return f"Error: {e}"


@tool
def github_search(query: str) -> str:
    """Search publicly accessible GitHub repositories with the supplied repository-search query. Return up to five matches with repository name, star count, URL, and description; this does not search private repositories."""
    try:
        data = requests.get(
            "https://api.github.com/search/repositories",
            params={"q": query, "per_page": 5}, headers=HEADERS, timeout=10,
        ).json()
        rows = [f"{r['full_name']} ({r['stargazers_count']} stars)\n{r['html_url']}\n{r['description']}"
                for r in data.get("items", [])]
        return "\n\n".join(rows) or "No repositories found."
    except Exception as e:
        return f"Error: {e}"


@tool
def dns_lookup(hostname: str) -> str:
    """Resolve a host name to its IPv4 address using the system DNS resolver. Provide a host name rather than a full URL; lookup failures are returned as error text."""
    try:
        return socket.gethostbyname(hostname)
    except Exception as e:
        return f"Error: {e}"


@tool
def check_website_up(url: str) -> str:
    """Check whether a public HTTP or HTTPS URL responds and report its HTTP status code and elapsed response time. A non-success status still indicates that a server responded; network or timeout failures are reported separately."""
    if not _is_public_url(url):
        return "Error: only public http(s) URLs are allowed."
    try:
        resp = requests.get(url, headers=HEADERS, timeout=10)
        return f"Status {resp.status_code}, answered in {resp.elapsed.total_seconds():.2f}s"
    except Exception as e:
        return f"Down or unreachable: {e}"


# =====================================================================
# 4. FILES AND DOCUMENTS (all locked inside the workspace folder)
# =====================================================================
@tool
def append_file(path: str, content: str) -> str:
    """Append the supplied text to a file in the agent workspace, creating parent directories and the file when needed. The path must remain inside the workspace; the result reports the number of characters appended."""
    try:
        target = _safe_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as f:
            f.write(content)
        return f"Appended {len(content)} characters to {path}"
    except Exception as e:
        return f"Error: {e}"


@tool
def delete_file(path: str) -> str:
    """Delete an existing file inside the agent workspace after requesting explicit user approval. The operation is refused if the file is absent or approval is declined; paths outside the workspace are not permitted."""
    try:
        target = _safe_path(path)
        if not target.is_file():
            return "Error: file not found."
        if not _approve(f"DELETE the file {path}"):
            return "The user declined. Nothing was deleted."
        target.unlink()
        return f"Deleted {path}"
    except Exception as e:
        return f"Error: {e}"


@tool
def move_file(source: str, destination: str) -> str:
    """Move or rename a file from one workspace-relative path to another, creating destination parent directories as needed. Both paths must remain inside the workspace; the result reports success or the encountered error."""
    try:
        src, dst = _safe_path(source), _safe_path(destination)
        dst.parent.mkdir(parents=True, exist_ok=True)
        src.rename(dst)
        return f"Moved {source} to {destination}"
    except Exception as e:
        return f"Error: {e}"


@tool
def search_in_files(text: str) -> str:
    """Search readable text files throughout the agent workspace for a case-insensitive substring. Return matching relative paths, line numbers, and excerpts, capped at 30 results; binary and unreadable files are skipped."""
    hits = []
    for p in WORKSPACE.rglob("*"):
        if not p.is_file():
            continue
        try:
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if text.lower() in line.lower():
                    hits.append(f"{p.relative_to(WORKSPACE)}:{n}: {line.strip()[:150]}")
        except Exception:
            continue  # skip binary or unreadable files
    return "\n".join(hits[:30]) or "No matches."


@tool
def read_pdf(path: str, max_pages: int = 10) -> str:
    """Extract selectable text from a PDF stored in the agent workspace, reading at most max_pages pages and limiting the returned text length. Scanned pages without an embedded text layer may produce no text and require OCR instead."""
    try:
        from pypdf import PdfReader
        reader = PdfReader(str(_safe_path(path)))
        pages = [(p.extract_text() or "") for p in reader.pages[:max_pages]]
        return _clip("\n\n".join(pages)) or "No text found (maybe a scanned PDF)."
    except Exception as e:
        return f"Error: {e}"


@tool
def read_docx(path: str) -> str:
    """Extract paragraph text from a Word DOCX document in the agent workspace. The returned text is length-limited; tables and other non-paragraph content may not be included."""
    try:
        import docx
        document = docx.Document(str(_safe_path(path)))
        return _clip("\n".join(p.text for p in document.paragraphs))
    except Exception as e:
        return f"Error: {e}"


@tool
def read_spreadsheet(path: str) -> str:
    """Summarize a CSV or Excel spreadsheet in the agent workspace with its dimensions, column names, first five rows, and descriptive statistics. The result is length-limited; CSV is selected by the .csv extension and other supported input is read as Excel."""
    try:
        import pandas as pd
        target = _safe_path(path)
        df = pd.read_csv(target) if target.suffix.lower() == ".csv" else pd.read_excel(target)
        return _clip(
            f"Shape: {df.shape[0]} rows x {df.shape[1]} columns\n"
            f"Columns: {list(df.columns)}\n\nFirst rows:\n{df.head(5).to_string()}\n\n"
            f"Statistics:\n{df.describe(include='all').to_string()}"
        )
    except Exception as e:
        return f"Error: {e}"


# =====================================================================
# 5. SCREEN, KEYBOARD, MOUSE AND CLIPBOARD (controls your real computer)
# =====================================================================
@tool
def take_screenshot() -> str:
    """Capture the primary monitor and save the image as a timestamped PNG in the agent workspace. This accesses the current desktop display and returns the saved filename or an error."""
    try:
        import mss
        name = f"screenshot_{datetime.now():%Y%m%d_%H%M%S}.png"
        with mss.mss() as sct:
            sct.shot(mon=1, output=str(WORKSPACE / name))
        return name
    except Exception as e:
        return f"Error: {e}"


@tool
def read_text_from_image(path: str) -> str:
    """Use OCR to extract visible text from an image in the agent workspace. Requires the Tesseract executable and Python dependencies to be installed; the extracted text is length-limited."""
    try:
        import pytesseract
        from PIL import Image
        return _clip(pytesseract.image_to_string(Image.open(_safe_path(path)))) or "No text found."
    except Exception as e:
        return f"Error: {e}"


@tool
def get_screen_size() -> str:
    """Return the active display width and height in pixels. This reads local display metadata and requires the desktop automation dependency."""
    import pyautogui
    w, h = pyautogui.size()
    return f"{w}x{h}"


@tool
def move_mouse(x: int, y: int) -> str:
    """Move the local mouse pointer to the specified screen coordinates. Coordinates are pixel positions relative to the desktop; this performs a real desktop action and returns the resulting position."""
    import pyautogui
    pyautogui.moveTo(x, y, duration=0.2)
    return f"Mouse at ({x}, {y})"


@tool
def mouse_click(x: int, y: int, button: str = "left") -> str:
    """Click the local desktop at the specified screen coordinates using the left, right, or middle mouse button. This performs a real click in whichever application is at that position."""
    import pyautogui
    pyautogui.click(x, y, button=button)
    return f"Clicked {button} at ({x}, {y})"


@tool
def type_text(text: str) -> str:
    """Type the supplied plain text into whichever local application currently has keyboard focus. This sends real keystrokes to the active window and is not suitable for special-key combinations."""
    import pyautogui
    pyautogui.write(text, interval=0.02)
    return f"Typed {len(text)} characters"


@tool
def press_key(key: str) -> str:
    """Press one supported keyboard key, such as enter, tab, esc, down, or f5, in the currently focused local application. This performs a real keyboard action."""
    import pyautogui
    pyautogui.press(key)
    return f"Pressed {key}"


@tool
def hotkey(combo: str) -> str:
    """Press a local keyboard shortcut expressed as key names separated by plus signs, such as ctrl+c or alt+tab. Each component is passed to the desktop automation library as a key name."""
    import pyautogui
    pyautogui.hotkey(*combo.lower().split("+"))
    return f"Pressed {combo}"


@tool
def scroll_screen(amount: int) -> str:
    """Scroll the local desktop using the mouse wheel by the requested number of increments. Positive values scroll up and negative values scroll down in the currently active area."""
    import pyautogui
    pyautogui.scroll(amount)
    return f"Scrolled {amount}"


@tool
def clipboard_read() -> str:
    """Read and return the current text contents of the local system clipboard, capped to a safe response length. Non-text clipboard contents may not be available as text."""
    import pyperclip
    return _clip(pyperclip.paste()) or "Clipboard is empty."


@tool
def clipboard_write(text: str) -> str:
    """Replace the local system clipboard contents with the supplied text. This changes clipboard state and returns the number of characters copied."""
    import pyperclip
    pyperclip.copy(text)
    return f"Copied {len(text)} characters"


@tool
def open_url(url: str) -> str:
    """Open a valid HTTP or HTTPS URL in the user?s default web browser. This launches or switches the local browser; other URL schemes are rejected."""
    if urlparse(url).scheme not in ("http", "https"):
        return "Error: only http(s) URLs are allowed."
    webbrowser.open(url)
    return f"Opened {url}"


@tool
def open_in_default_app(path: str) -> str:
    """Open a file from the agent workspace with the operating system?s default application for that file type. The path must remain inside the workspace; opening the file may launch a local application."""
    try:
        target = str(_safe_path(path))
        if sys.platform.startswith("win"):
            os.startfile(target)
        elif sys.platform == "darwin":
            subprocess.run(["open", target], check=True)
        else:
            subprocess.run(["xdg-open", target], check=True)
        return f"Opened {path}"
    except Exception as e:
        return f"Error: {e}"


@tool
def speak(text: str) -> str:
    """Read the supplied text aloud through the computer?s configured text-to-speech engine. This produces audible output and reports an error if speech synthesis is unavailable."""
    try:
        import pyttsx3
        engine = pyttsx3.init()
        engine.say(text)
        engine.runAndWait()
        return "Spoken."
    except Exception as e:
        return f"Error: {e}"


@tool
def desktop_notification(title: str, message: str) -> str:
    """Display a desktop notification with the supplied title and message. The notification is shown locally for a short duration and requires a compatible notification service."""
    try:
        from plyer import notification
        notification.notify(title=title, message=message, timeout=8)
        return "Notification shown."
    except Exception as e:
        return f"Error: {e}"


# =====================================================================
# 6. IMAGES AND CHARTS
# =====================================================================
@tool
def image_info(path: str) -> str:
    """Inspect an image in the agent workspace and report its pixel dimensions, detected format, and color mode. The image is read but not modified."""
    try:
        from PIL import Image
        img = Image.open(_safe_path(path))
        return f"{img.width}x{img.height}, format {img.format}, mode {img.mode}"
    except Exception as e:
        return f"Error: {e}"


@tool
def resize_image(path: str, width: int) -> str:
    """Resize an image in the agent workspace to the requested width while preserving its aspect ratio, then save a new sibling file with _resized in its name. The original image is left unchanged."""
    try:
        from PIL import Image
        source = _safe_path(path)
        img = Image.open(source)
        new = img.resize((width, int(img.height * width / img.width)))
        out = source.with_name(f"{source.stem}_resized{source.suffix}")
        new.save(out)
        return f"Saved {out.name} ({new.width}x{new.height})"
    except Exception as e:
        return f"Error: {e}"


@tool
def make_chart(kind: str, title: str, labels: list[str], values: list[float], filename: str = "chart.png") -> str:
    """Create a bar, line, or pie chart from matching label and numeric-value lists and save it as an image in the agent workspace. The chart kind must be bar, line, or pie; the output path is workspace-restricted."""
    try:
        import matplotlib
        matplotlib.use("Agg")  # draw to a file, no window
        import matplotlib.pyplot as plt
        if kind not in ("bar", "line", "pie"):
            return "Error: kind must be 'bar', 'line' or 'pie'."
        if len(labels) != len(values):
            return "Error: labels and values must be the same length."
        fig, ax = plt.subplots(figsize=(8, 5))
        if kind == "bar":
            ax.bar(labels, values)
        elif kind == "line":
            ax.plot(labels, values, marker="o")
        else:
            ax.pie(values, labels=labels, autopct="%1.0f%%")
        ax.set_title(title)
        fig.tight_layout()
        fig.savefig(_safe_path(filename))
        plt.close(fig)
        return f"Saved chart to {filename}"
    except Exception as e:
        return f"Error: {e}"


@tool
def generate_qr_code(text: str, filename: str = "qr.png") -> str:
    """Generate a QR-code image containing the supplied text or URL and save it to a relative path in the agent workspace. The result reports the saved filename or an error."""
    try:
        import qrcode
        qrcode.make(text).save(_safe_path(filename))
        return f"Saved QR code to {filename}"
    except Exception as e:
        return f"Error: {e}"


# =====================================================================
# 7. REAL BROWSER AUTOMATION (Playwright, remembers the page between calls)
# =====================================================================
_browser = {"pw": None, "browser": None, "page": None}


def _page():
    """Start the browser the first time it is needed, then reuse the same page."""
    if _browser["page"] is None:
        from playwright.sync_api import sync_playwright
        _browser["pw"] = sync_playwright().start()
        _browser["browser"] = _browser["pw"].chromium.launch(headless=True)
        _browser["page"] = _browser["browser"].new_page()
    return _browser["page"]


@tool
def browser_open(url: str) -> str:
    """Navigate the persistent headless browser to a public HTTP or HTTPS URL and return the loaded page title. This establishes or replaces the browser?s current page; private, loopback, and unsupported URLs are rejected."""
    if not _is_public_url(url):
        return "Error: only public http(s) URLs are allowed."
    try:
        page = _page()
        page.goto(url, timeout=20000)
        return f"Opened: {page.title()}"
    except Exception as e:
        return f"Error: {e}"


@tool
def browser_get_text() -> str:
    """Return the visible body text from the page currently loaded in the persistent headless browser. The extracted text is capped; open a page first with browser_open."""
    try:
        return _clip(_page().inner_text("body"))
    except Exception as e:
        return f"Error: {e}"


@tool
def browser_click(selector: str) -> str:
    """Click an element on the page currently loaded in the persistent headless browser using a CSS selector or supported Playwright selector. The click affects the page state and returns an error if the target cannot be found or clicked."""
    try:
        _page().click(selector, timeout=5000)
        return f"Clicked {selector}"
    except Exception as e:
        return f"Error: {e}"


@tool
def browser_fill(selector: str, text: str) -> str:
    """Replace the contents of a form field on the current browser page with the supplied text, locating the field by selector. This changes page state but does not submit the form."""
    try:
        _page().fill(selector, text, timeout=5000)
        return f"Filled {selector}"
    except Exception as e:
        return f"Error: {e}"


@tool
def browser_screenshot() -> str:
    """Capture the current page in the persistent headless browser and save a timestamped PNG in the agent workspace. The tool returns the filename or an error if no page is available."""
    try:
        name = f"page_{datetime.now():%Y%m%d_%H%M%S}.png"
        _page().screenshot(path=str(WORKSPACE / name))
        return name
    except Exception as e:
        return f"Error: {e}"


@tool
def browser_close() -> str:
    """Close the persistent headless browser and release its Playwright resources. This ends the current browser session; a later browser tool call can start a new one."""
    if _browser["browser"]:
        _browser["browser"].close()
        _browser["pw"].stop()
        _browser.update(pw=None, browser=None, page=None)
    return "Browser closed."


# =====================================================================
# 8. SYSTEM, CODE AND DEVELOPER TOOLS
# =====================================================================
@tool
def system_info() -> str:
    """Report basic host information, including operating-system name and release, Python version, CPU count, memory usage, and free disk space. Values are read from the machine where the agent process is running."""
    import psutil
    mem, disk = psutil.virtual_memory(), psutil.disk_usage("/")
    return (f"OS: {platform.system()} {platform.release()}\nPython: {platform.python_version()}\n"
            f"CPU cores: {os.cpu_count()}\nRAM: {mem.used / 1e9:.1f} of {mem.total / 1e9:.1f} GB used\n"
            f"Disk: {disk.free / 1e9:.1f} GB free")


@tool
def run_python(code: str, timeout_seconds: int = 10) -> str:
    """Execute the supplied Python source in a separate process with the agent workspace as its working directory and return captured output. User approval is required; this is not a security sandbox, so the code can access the host within the process permissions, and execution is time-limited."""
    print(f"\n--- code ---\n{code}\n------------")
    if not _approve("run this Python code"):
        return "The user declined. Nothing was run."
    try:
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=WORKSPACE,
            capture_output=True, text=True, timeout=timeout_seconds,
        )
        return _clip(result.stdout + result.stderr) or "(no output)"
    except subprocess.TimeoutExpired:
        return f"Stopped: code ran longer than {timeout_seconds} seconds."


@tool
def run_shell(command: str) -> str:
    """Execute the supplied shell command with the agent workspace as its working directory and return captured output. User approval is required; this is not a security sandbox, shell commands may affect the host, and execution is limited to 30 seconds."""
    if not _approve(f"run the shell command: {command}"):
        return "The user declined. Nothing was run."
    try:
        result = subprocess.run(
            command, shell=True, cwd=WORKSPACE,
            capture_output=True, text=True, timeout=30,
        )
        return _clip(result.stdout + result.stderr) or "(no output)"
    except subprocess.TimeoutExpired:
        return "Stopped: command ran longer than 30 seconds."


@tool
def git_info(action: str, repo_path: str = ".") -> str:
    """Read the status, latest ten commit subjects, or diff summary for a Git repository. Choose action status, log, or diff and optionally provide a repository path; the operation is read-only and returns an error for unsupported actions."""
    commands = {
        "status": ["git", "status", "--short"],
        "log": ["git", "log", "--oneline", "-10"],
        "diff": ["git", "diff", "--stat"],
    }
    if action not in commands:
        return "Error: action must be 'status', 'log' or 'diff'."
    try:
        result = subprocess.run(commands[action], cwd=repo_path, capture_output=True, text=True, timeout=15)
        return _clip(result.stdout + result.stderr) or "(nothing to report)"
    except Exception as e:
        return f"Error: {e}"


# =====================================================================
# 9. DATABASE (SQLite). query_database (read-only) is in tools.py
# =====================================================================
@tool
def list_tables() -> str:
    """List table names in the configured SQLite database using a read-only connection. The result contains one table name per line or indicates that the database has no tables."""
    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        conn.close()
        return "\n".join(r[0] for r in rows) or "No tables."
    except Exception as e:
        return f"Error: {e}"


@tool
def describe_table(table: str) -> str:
    """Show the column names and declared data types for a table in the configured SQLite database. Provide a simple table identifier; invalid identifiers are rejected and missing tables are reported."""
    if not re.fullmatch(r"\w+", table):
        return "Error: invalid table name."
    try:
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        conn.close()
        return "\n".join(f"{r[1]} ({r[2]})" for r in rows) or "Table not found."
    except Exception as e:
        return f"Error: {e}"


@tool
def execute_sql_write(sql: str) -> str:
    """Execute a database-changing SQL statement against the configured SQLite database after requesting explicit user approval. Use only the intended INSERT, UPDATE, or DELETE operation; the result reports affected rows or an error."""
    if not _approve(f"change the database with: {sql}"):
        return "The user declined. Nothing was changed."
    try:
        conn = sqlite3.connect(DB_PATH)
        cur = conn.execute(sql)
        conn.commit()
        changed = cur.rowcount
        conn.close()
        return f"Done. {changed} row(s) affected."
    except Exception as e:
        return f"Error: {e}"


# =====================================================================
# 10. MESSAGING (every outgoing message needs human approval)
# Credentials come from environment variables, never from the model.
# =====================================================================
@tool
def send_email_smtp(to: str, subject: str, body: str) -> str:
    """Send an email using the configured SMTP account after explicit user approval. Provide the recipient, subject, and body; credentials and server settings must be configured through EMAIL_USER, EMAIL_PASSWORD, and SMTP_HOST environment variables."""
    if not _approve(f"email {to} with subject '{subject}'"):
        return "The user declined. The email was NOT sent."
    try:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = os.environ["EMAIL_USER"], to, subject
        msg.set_content(body)
        with smtplib.SMTP_SSL(os.environ["SMTP_HOST"], 465) as server:
            server.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASSWORD"])
            server.send_message(msg)
        return "Email sent."
    except Exception as e:
        return f"Error: {e}"


@tool
def read_inbox(count: int = 5) -> str:
    """Read sender, subject, and date headers for up to the requested number of latest messages in the configured inbox without marking messages as read. Requires EMAIL_USER, EMAIL_PASSWORD, and IMAP_HOST environment variables; message bodies are not retrieved."""
    try:
        with imaplib.IMAP4_SSL(os.environ["IMAP_HOST"]) as mail:
            mail.login(os.environ["EMAIL_USER"], os.environ["EMAIL_PASSWORD"])
            mail.select("INBOX", readonly=True)
            _, data = mail.search(None, "ALL")
            out = []
            for msg_id in reversed(data[0].split()[-count:]):
                _, parts = mail.fetch(msg_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                msg = message_from_bytes(parts[0][1])
                out.append(f"From: {msg['From']}\nSubject: {msg['Subject']}\nDate: {msg['Date']}")
        return "\n\n".join(out) or "Inbox is empty."
    except Exception as e:
        return f"Error: {e}"


@tool
def send_slack_message(message: str) -> str:
    """Post the supplied message to the configured Slack incoming webhook after explicit user approval. Configure SLACK_WEBHOOK_URL in the environment; the tool reports successful delivery or an error."""
    if not _approve(f"post to Slack: {message[:100]}"):
        return "The user declined. Nothing was sent."
    try:
        requests.post(os.environ["SLACK_WEBHOOK_URL"], json={"text": message}, timeout=10).raise_for_status()
        return "Posted to Slack."
    except Exception as e:
        return f"Error: {e}"


@tool
def send_discord_message(message: str) -> str:
    """Post the supplied message to the configured Discord webhook after explicit user approval. Configure DISCORD_WEBHOOK_URL in the environment; the tool reports successful delivery or an error."""
    if not _approve(f"post to Discord: {message[:100]}"):
        return "The user declined. Nothing was sent."
    try:
        requests.post(os.environ["DISCORD_WEBHOOK_URL"], json={"content": message}, timeout=10).raise_for_status()
        return "Posted to Discord."
    except Exception as e:
        return f"Error: {e}"


@tool
def send_telegram_message(message: str) -> str:
    """Send the supplied message to the configured Telegram chat after explicit user approval. Configure TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in the environment; the tool reports successful delivery or an error."""
    if not _approve(f"send on Telegram: {message[:100]}"):
        return "The user declined. Nothing was sent."
    try:
        url = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage"
        requests.post(url, json={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": message}, timeout=10).raise_for_status()
        return "Sent on Telegram."
    except Exception as e:
        return f"Error: {e}"


# =====================================================================
# 11. MEMORY, TASKS AND ASKING THE HUMAN
# =====================================================================
MEMORY_FILE = WORKSPACE / "memory.json"
TASKS_FILE = WORKSPACE / "tasks.json"


def _load(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


@tool
def remember(key: str, value: str) -> str:
    """Persist a text value under a caller-supplied key in the agent?s local memory file for use in later sessions. Provide a descriptive key and the fact to store; the operation overwrites any existing value for that key."""
    data = _load(MEMORY_FILE, {})
    data[key] = value
    _save(MEMORY_FILE, data)
    return f"Remembered {key}."


@tool
def recall(key: str) -> str:
    """Retrieve a previously stored value by key from the agent?s local memory file. Use the special key all to return every saved item; an unknown key returns a clear not-found message."""
    data = _load(MEMORY_FILE, {})
    if key == "all":
        return json.dumps(data, indent=2) if data else "Nothing saved yet."
    return data.get(key, "Nothing saved under that key.")


@tool
def forget(key: str) -> str:
    """Remove a saved memory entry identified by key from the agent?s local memory file. The result confirms deletion or reports that no entry existed; other saved entries are preserved."""
    data = _load(MEMORY_FILE, {})
    if data.pop(key, None) is None:
        return "Nothing saved under that key."
    _save(MEMORY_FILE, data)
    return f"Forgot {key}."


@tool
def add_task(text: str) -> str:
    """Append a new unfinished item to the agent?s persistent to-do list. Provide the task description; the result includes the assigned task number."""
    tasks = _load(TASKS_FILE, [])
    tasks.append({"id": len(tasks) + 1, "text": text, "done": False})
    _save(TASKS_FILE, tasks)
    return f"Added task {len(tasks)}."


@tool
def list_tasks() -> str:
    """Return every item in the agent?s persistent to-do list with its task number and completion status. If the list is empty, the tool reports that there are no tasks."""
    tasks = _load(TASKS_FILE, [])
    return "\n".join(f"{t['id']}. [{'x' if t['done'] else ' '}] {t['text']}" for t in tasks) or "No tasks."


@tool
def complete_task(task_id: int) -> str:
    """Mark the to-do item with the specified task number as complete and persist the change. The tool confirms success or reports when no matching task exists."""
    tasks = _load(TASKS_FILE, [])
    for t in tasks:
        if t["id"] == task_id:
            t["done"] = True
            _save(TASKS_FILE, tasks)
            return f"Task {task_id} done."
    return "Task not found."


@tool
def ask_human(question: str) -> str:
    """Present a question to the user and wait synchronously for their response. Use this when a required decision or missing information cannot be safely inferred; the returned string is the user?s answer."""
    return input(f"\nAgent asks: {question}\n> ")


# =====================================================================
# TOOLKITS: pick only the group your agent needs (3-8 tools works best)
# =====================================================================
UTILITY_TOOLS = [add_days, days_between, convert_units, random_number, generate_password,
                 hash_text, base64_convert, regex_extract, word_count, json_query]
WEB_TOOLS = [http_request, extract_links, download_file, wikipedia_summary, get_weather,
             exchange_rate, read_rss, youtube_transcript, github_search, dns_lookup, check_website_up]
FILE_TOOLS = [append_file, delete_file, move_file, search_in_files, read_pdf, read_docx, read_spreadsheet]
DESKTOP_TOOLS = [take_screenshot, read_text_from_image, get_screen_size, move_mouse, mouse_click,
                 type_text, press_key, hotkey, scroll_screen, clipboard_read, clipboard_write,
                 open_url, open_in_default_app, speak, desktop_notification]
IMAGE_TOOLS = [image_info, resize_image, make_chart, generate_qr_code]
BROWSER_TOOLS = [browser_open, browser_get_text, browser_click, browser_fill, browser_screenshot, browser_close]
SYSTEM_TOOLS = [system_info, run_python, run_shell, git_info]
DATABASE_TOOLS = [list_tables, describe_table, execute_sql_write]
MESSAGING_TOOLS = [send_email_smtp, read_inbox, send_slack_message, send_discord_message, send_telegram_message]
MEMORY_TOOLS = [remember, recall, forget, add_task, list_tasks, complete_task, ask_human]

EVERY_TOOL = (UTILITY_TOOLS + WEB_TOOLS + FILE_TOOLS + DESKTOP_TOOLS + IMAGE_TOOLS + BROWSER_TOOLS
              + SYSTEM_TOOLS + DATABASE_TOOLS + MESSAGING_TOOLS + MEMORY_TOOLS)
