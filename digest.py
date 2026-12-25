import os, re, sys, smtplib, datetime, requests
from email.mime.text import MIMEText

MODEL = "gemini-helium"


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def target_month():
    m = os.environ.get("TARGET_MONTH", "").strip()
    if m:
        return m
    first = datetime.date.today().replace(day=1)
    prev = first - datetime.timedelta(days=1)
    return prev.strftime("%Y-%m")


def ask(system, user):
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
    body = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "tools": [{"google_search": {}}, {"url_context": {}}],
    }
    for _ in range(2):
        r = requests.post(
            url,
            headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
            json=body,
            timeout=600,
        )
        if r.status_code == 200:
            break
        print("Gemini error", r.status_code, r.text[:500])
    else:
        return ""
    try:
        parts = r.json()["candidates"][0]["content"]["parts"]
        return "\n".join(p.get("text", "") for p in parts).strip()
    except Exception:
        print("Gemini bad response", r.text[:500])
        return ""


def resolve_links(text):
    pat = re.compile(
        r"https://vertexaisearch\.cloud\.google\.com/grounding-api-redirect/[A-Za-z0-9_\-=]+"
    )
    cache = {}

    def fix(m):
        u = m.group(0)
        if u not in cache:
            try:
                r = requests.get(
                    u,
                    allow_redirects=True,
                    timeout=20,
                    stream=True,
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                final = r.url
                r.close()
                cache[u] = u if "vertexaisearch" in final else final
            except Exception:
                cache[u] = u
        return cache[u]

    return pat.sub(fix, text)


def new_rows(report, registry):
    i = report.rfind("Блок 4")
    if i < 0:
        return []
    rows = []
    for line in report[i:].splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        if not s.strip("|-: "):
            continue
        if re.match(r"\|\s*(Год|Year)\b", s, re.I):
            continue
        if s in registry:
            continue
        rows.append(s)
    return rows


def send(month, body):
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = f"Мониторинг символики Генуи: {month}"
    msg["From"] = os.environ["EMAIL_FROM"]
    msg["To"] = os.environ["EMAIL_TO"]
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(os.environ["EMAIL_FROM"], os.environ["GMAIL_APP_PASSWORD"].replace(" ", ""))
        s.send_message(msg)


def main():
    month = target_month()
    system = read("monitor.md") + "\n\n=====\nФАЙЛ criteria.md:\n\n" + read("criteria.md")
    registry = read("registry.md")
    fixed = resolve_links(registry)
    if fixed != registry:
        with open("registry.md", "w", encoding="utf-8") as f:
            f.write(fixed)
        registry = fixed
        
    user = (
        f"TARGET_MONTH: {month}\n"
        f"Сегодняшняя дата: {datetime.date.today().isoformat()}\n\n"
        f"REGISTRY_FILE (содержимое registry.md):\n\n{registry}\n\n"
        "Выполни ежемесячный мониторинг по инструкции. Используй поиск в интернете "
        "и чтение страниц. Не выдумывай публикации и ссылки: указывай только то, "
        "что реально нашёл и открыл."
    )
    report = ask(system, user)
    if not report:
        print("Отчёт не получен")
        sys.exit(1)
    report = resolve_links(report)
    rows = new_rows(report, registry)
    if rows:
        with open("registry.md", "a", encoding="utf-8") as f:
            if not registry.endswith("\n"):
                f.write("\n")
            f.write("\n".join(rows) + "\n")
    send(month, report)
    print(f"Отчёт за {month} отправлен, новых строк в реестре: {len(rows)}")


main()
