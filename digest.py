import os, json, smtplib, datetime, requests
from email.mime.text import MIMEText

QUERIES = [
    "Genova immagine della città storia",
    "piazze di Genova storia urbanistica",
    "Genoa urban history piazza",
    "Genoa architecture history",
]
DAYS = 14
MODEL = "gemini-3.5-flash-lite"
SEEN_FILE = "seen.json"


def load_seen():
    try:
        return set(json.load(open(SEEN_FILE, encoding="utf-8")))
    except Exception:
        return set()


def abstract_text(inv):
    if not inv:
        return ""
    words = {}
    for w, positions in inv.items():
        for p in positions:
            words[p] = w
    return " ".join(words[i] for i in sorted(words))


def fetch_works():
    since = (datetime.date.today() - datetime.timedelta(days=DAYS)).isoformat()
    found = {}
    for q in QUERIES:
        r = requests.get(
            "https://api.openalex.org/works",
            params={
                "search": q,
                "filter": f"from_publication_date:{since}",
                "per-page": 15,
                "mailto": os.environ["EMAIL_FROM"],
            },
            timeout=60,
        )
        if r.status_code != 200:
            continue
        for w in r.json().get("results", []):
            found[w["id"]] = w
    return list(found.values())


def summarize(title, abstract):
    prompt = (
        "Сделай резюме публикации на русском языке в 3-4 предложениях. "
        "Опирайся только на данные ниже, ничего не придумывай. "
        "Если данных мало, так и скажи.\n\n"
        f"Название: {title}\nАннотация: {abstract or 'нет'}"
    )
    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
        json={"contents": [{"parts": [{"text": prompt}]}]},
        timeout=120,
    )
    if r.status_code != 200:
        print("Gemini error", r.status_code, r.text[:300])
        return "Резюме получить не удалось."
    try:
        return r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except Exception:
        print("Gemini bad response", r.text[:300])
        return "Резюме получить не удалось."


def relevant(w):
    t = ((w.get("display_name") or "") + " " + abstract_text(w.get("abstract_inverted_index"))).lower()
    return any(k in t for k in ("genova", "genoa", "genovese", "genoese", "liguri"))


def send(body):
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = "Дайджест по истории Генуи"
    msg["From"] = os.environ["EMAIL_FROM"]
    msg["To"] = os.environ["EMAIL_TO"]
    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as s:
        s.login(os.environ["EMAIL_FROM"], os.environ["GMAIL_APP_PASSWORD"].replace(" ", ""))
        s.send_message(msg)


def main():
    seen = load_seen()
    works = [w for w in fetch_works() if w["id"] not in seen and relevant(w)]
    if not works:
        print("Новых публикаций нет")
        return
    parts = []
    for w in works[:20]:
        title = w.get("display_name") or "Без названия"
        link = w.get("doi") or w["id"]
        date = w.get("publication_date", "")
        text = summarize(title, abstract_text(w.get("abstract_inverted_index")))
        parts.append(f"{title}\n{date}\n{link}\n{text}")
        seen.add(w["id"])
    send("\n\n----------\n\n".join(parts))
    json.dump(sorted(seen), open(SEEN_FILE, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"Отправлено публикаций: {len(parts)}")


main()
