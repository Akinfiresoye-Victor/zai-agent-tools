# zai-agent-tools

[![PyPI](https://img.shields.io/pypi/v/zai-agent-tools)](https://pypi.org/project/zai-agent-tools/)
[![Python](https://img.shields.io/pypi/pyversions/zai-agent-tools)](https://pypi.org/project/zai-agent-tools/)
[![CI](https://github.com/Akinfiresoye-Victor/zai-agent-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/Akinfiresoye-Victor/zai-agent-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)


A toolbox of ready-made [LangChain](https://python.langchain.com) `@tool` functions for AI agents. Pick the groups you need, hand them to your agent, and go.

- Plain Python functions, with no agent loop included. Use them with any LangChain-compatible agent.
- Heavy libraries are imported lazily, so you only install what you use.
- Risky actions (shell, email, file deletion, database writes) require approval, and you control how approval works.

## Installation

```bash
pip install zai-agent-tools
```

Install only the extras you need:

```bash
pip install "zai-agent-tools[web,files]"
```

| Extra     | Adds support for                                        |
|-----------|---------------------------------------------------------|
| `web`     | link extraction, RSS, YouTube transcripts               |
| `files`   | PDF, Word and spreadsheet reading                       |
| `images`  | image resizing, charts, QR codes                        |
| `desktop` | screenshots, OCR, mouse, keyboard, clipboard, speech    |
| `browser` | headless browser automation (Playwright)                |
| `system`  | system information                                      |
| `all`     | everything above                                        |

If you use the `browser` extra, also run:

```bash
playwright install chromium
```

OCR (`read_text_from_image`) additionally needs the [Tesseract](https://github.com/tesseract-ocr/tesseract) program installed on your system.

## Quick start

```python
from agent_tools import WEB_TOOLS, FILE_TOOLS

tools = WEB_TOOLS + FILE_TOOLS
agent = create_agent(model, tools=tools)   # your LangChain agent setup
```

You can also import individual tools:

```python
from agent_tools import get_weather, wikipedia_summary

print(get_weather.invoke({"city": "Ibadan"}))
```

> Tip: agents work best with a small, focused set of tools (roughly 3 to 8). Pick the groups you need instead of using `EVERY_TOOL`.

## Toolkits

| Toolkit          | What it contains                                                              |
|------------------|-------------------------------------------------------------------------------|
| `UTILITY_TOOLS`  | dates, unit conversion, random numbers, passwords, hashing, Base64, regex, JSON |
| `WEB_TOOLS`      | HTTP requests, links, downloads, Wikipedia, weather, exchange rates, RSS, YouTube, GitHub, DNS |
| `FILE_TOOLS`     | append, delete, move, search, and read PDF, DOCX and spreadsheets             |
| `DESKTOP_TOOLS`  | screenshots, OCR, mouse, keyboard, clipboard, open apps, speech, notifications |
| `IMAGE_TOOLS`    | image info, resize, charts, QR codes                                          |
| `BROWSER_TOOLS`  | open pages, read text, click, fill forms, screenshot                          |
| `SYSTEM_TOOLS`   | system info, run Python, run shell, Git info                                  |
| `DATABASE_TOOLS` | list tables, describe tables, approved SQL writes (SQLite)                    |
| `MESSAGING_TOOLS`| email (SMTP/IMAP), Slack, Discord, Telegram                                   |
| `MEMORY_TOOLS`   | remember/recall/forget, to-do list, ask the human                             |

`EVERY_TOOL` combines all of them.

## Human approval

Tools that can change things (running code, sending messages, deleting files, writing to a database) ask for approval first. By default this is a `y/n` prompt in the terminal.

In a web app, notebook, or server, `input()` will not work, so register your own handler:

```python
from agent_tools import set_approval_handler, set_ask_handler

def my_approval(description: str) -> bool:
    # Show an Approve/Deny button in your UI, then return True or False
    return False   # example: deny everything

set_approval_handler(my_approval)
set_ask_handler(lambda question: "I don't know")   # used by the ask_human tool
```

## Configuration

Set these environment variables as needed. Credentials are read from the environment and are never exposed to the model.

| Variable                | Used for                                          |
|-------------------------|---------------------------------------------------|
| `AGENT_TOOLS_WORKSPACE` | Folder the file tools are restricted to (default `agent_workspace`) |
| `AGENT_TOOLS_DB`        | SQLite database path (default `app.db`)           |
| `EMAIL_USER`, `EMAIL_PASSWORD` | Email login                                |
| `SMTP_HOST`             | Outgoing mail server                              |
| `IMAP_HOST`             | Incoming mail server                              |
| `SLACK_WEBHOOK_URL`     | Slack messages                                    |
| `DISCORD_WEBHOOK_URL`   | Discord messages                                  |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram messages                |

## Security: please read

These tools give an AI model real power over a real machine. Treat them accordingly.

- **`run_python` and `run_shell` are NOT sandboxes.** Approved code runs with your user's permissions and can read, change, or delete anything you can. Only approve what you have read and understood.
- **Desktop tools** (`mouse_click`, `type_text`, `hotkey`, and similar) control your actual screen and keyboard and do not ask for approval. Do not give them to an agent you do not fully trust.
- **File tools are confined to the workspace folder**, and web tools refuse localhost and private network addresses. These are basic safeguards, not a guarantee.
- A webpage, email, or document read by the agent can contain hidden instructions (prompt injection). Do not combine untrusted content with powerful tools (shell, email, desktop) without careful approval.
- Never hard-code passwords or API keys. Use environment variables.
- `hash_text` offers MD5 and SHA-1 for compatibility only. Do not use them for passwords or security.

Use at your own risk. See the license for the full disclaimer.

## Development

```bash
git clone https://github.com/Akinfiresoye-Victor/zai-agent-tools
cd agent-tools
pip install -e ".[all]"
```

Contributions and issues are welcome.

## License

[MIT](LICENSE)