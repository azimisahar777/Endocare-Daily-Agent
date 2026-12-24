import os
import re
import json
import time
import random
import datetime
import urllib.parse
import xml.etree.ElementTree as ET
import requests
from google import genai
from google.genai import types

# تنظیمات کلیدها از متغیرهای محیطی (GitHub Secrets)
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
TELEGRAM_BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
TELEGRAM_CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()

HISTORY_FILE = "history.json"
ARCHIVE_FILE = "content_bank.md"

DEFAULT_HISTORY = {
    "sent_pubmed_ids": [],
    "sent_reddit_ids": [],
    "sent_recipes": [],
    "sent_breads": [],
    "sent_teas": [],
    "sent_yoga": [],
    "sent_video_ids": [],
    "sent_content_topics": [],
}

MEDITATION_QUERIES = [
    "endometriosis pelvic pain relief guided meditation",
    "chronic pelvic pain nervous system calming meditation",
    "guided meditation for menstrual cramps and inflammation",
    "body scan meditation for chronic pain relief",
    "vagus nerve relaxation meditation for pain",
]

SUBLIMINAL_QUERIES = [
    "endometriosis healing relaxation subliminal",
    "pelvic pain relief calming frequency music",
    "hormone balance stress relief relaxing audio",
    "deep cellular relaxation healing sound bath",
]

WEEKLY_MONETIZATION_STRATEGY = {
    0: "دوشنبه — ویدئوی بلند سئومحور (۸ تا ۱۲ دقیقه): هدف جذب ۴۰۰۰ ساعت واچ‌تایم از سرچ یوتیوب (Evergreen)",
    1: "سه‌شنبه — یوتیوب شورتس + ریلز وایرال (۴۵ ثانیه): هدف جذب سریع سابسکرایبر با قلاب علمی (باور غلط vs حقیقت)",
    2: "چهارشنبه — ویدئوی عملی (آشپزی ضدالتهاب / نان بدون گلوتن یا روتین یوگا): هدف نرخ ذخیره و واچ‌تایم بالا",
    3: "پنج‌شنبه — شورتس داستانی و همدلانه (Pain Point واقعی بیماران): هدف کامنت بالا و ورود به الگوریتم Browse",
    4: "جمعه — ویدئوی بلند تحلیلی (ترجمه مقاله روز) + بسته ویژه برنامه‌ریزی ضبط یکجا و لیست خرید هفتگی",
    5: "شنبه — ویدئوی لیست‌محور / اشتباهات رایج: بهترین فرمت برای نرخ کلیک (CTR) بسیار بالا",
    6: "یکشنبه — پست کامیونیتی نظرسنجی + استراتژی پلی‌لیست‌سازی برای Binge-Watching و جهش واچ‌تایم",
}


def clean_telegram_html(text: str) -> str:
    """تبدیل و پاک‌سازی تگ‌های HTML غیرمجاز تلگرام برای نمایش تمیز و خوانا"""
    if not text:
        return ""
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p>\s*<p[^>]*>", "\n\n", text)
    text = re.sub(r"(?i)</?p[^>]*>", "\n", text)
    text = re.sub(r"(?i)</?div[^>]*>", "\n", text)
    text = re.sub(r"(?i)<li[^>]*>", "\n• ", text)
    text = re.sub(r"(?i)</li>", "", text)
    text = re.sub(r"(?i)</?[uo]l[^>]*>", "\n", text)
    text = re.sub(r"(?i)<strong[^>]*>", "<b>", text)
    text = re.sub(r"(?i)</strong>", "</b>", text)
    text = re.sub(r"(?i)<em[^>]*>", "<i>", text)
    text = re.sub(r"(?i)</em>", "</i>", text)
    text = re.sub(r"(?i)<h[1-6][^>]*>", "\n<b>", text)
    text = re.sub(r"(?i)</h[1-6]>", "</b>\n", text)
    text = re.sub(r"(?i)<(?!/?(?:b|i|u|s|code|pre)\b|/?a\b)[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def check_telegram_pain_override() -> str:
    """بررسی خودکار آخرین پیام کاربر در تلگرام در ۲۴ ساعت گذشته"""
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates"
    try:
        resp = requests.get(url, params={"limit": 20}, timeout=15)
        if not resp.ok:
            return "normal"
        updates = resp.json().get("result", [])
        now_ts = time.time()
        for upd in reversed(updates):
            msg = upd.get("message", {})
            chat_id = str(msg.get("chat", {}).get("id", ""))
            msg_date = msg.get("date", 0)
            text = (msg.get("text") or "").strip().lower()

            if chat_id != str(TELEGRAM_CHAT_ID):
                continue
            if now_ts - msg_date > 86400:
                continue

            if any(k in text for k in ["/pain", "درد", "پریود", "عود", "flare"]):
                return "flare_up"
            if any(k in text for k in ["/ok", "خوبم", "عادی", "normal"]):
                return "normal"
    except Exception as e:
        print(f"Telegram getUpdates error: {e}")
    return "normal"


def determine_smart_status() -> dict:
    mode = check_telegram_pain_override()
    if mode == "flare_up":
        return {
            "mode": "flare_up",
            "label": "🔴 حالت عود درد (Flare-up Mode)",
            "instruction": (
                "⚠️ کاربر در ۲۴ ساعت گذشته اعلام درد کرده است (FLARE-UP MODE). "
                "رسپی غذا حتماً بسیار سبک و ۱۰ دقیقه‌ای باشد، یوگا فقط خوابیده روی تخت و تنفس‌درمانی باشد، "
                "و ایده یوتیوب/اینستاگرام حتماً بدون نیاز به دوربین (Faceless / Voice-over) طراحی شود."
            ),
        }
    return {
        "mode": "normal",
        "label": "🟢 حالت عادی",
        "instruction": (
            "🟢 وضعیت امروز: عادی. برنامه کامل تغذیه ضدالتهاب، یوگای ترمیمی و ضبط ویدئوی یوتیوب ارائه شود."
        ),
    }


def load_history() -> dict:
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for key, val in DEFAULT_HISTORY.items():
            data.setdefault(key, val)
        return data
    return {k: list(v) for k, v in DEFAULT_HISTORY.items()}


def save_history(history: dict) -> None:
    for key in history:
        history[key] = history[key][-90:]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def fetch_pubmed_articles(sent_ids: list, max_results: int = 2) -> list:
    """دریافت جدیدترین مقالات آندومتریوز به همراه متن کامل چکیده (Abstract) از PubMed"""
    search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    params = {
        "db": "pubmed",
        "term": "endometriosis[Title/Abstract] AND hasabstract[text]",
        "retmax": 40,
        "sort": "pub_date",
        "retmode": "json",
    }
    try:
        resp = requests.get(search_url, params=params, timeout=20)
        resp.raise_for_status()
        id_list = resp.json().get("esearchresult", {}).get("idlist", [])
        new_ids = [pid for pid in id_list if pid not in sent_ids][:max_results]
        if not new_ids:
            return []

        # دریافت متن کامل چکیده از طریق efetch XML
        fetch_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
        fetch_resp = requests.get(
            fetch_url,
            params={"db": "pubmed", "id": ",".join(new_ids), "retmode": "xml"},
            timeout=25,
        )
        fetch_resp.raise_for_status()
        root = ET.fromstring(fetch_resp.content)

        articles = []
        for art_elem in root.findall(".//PubmedArticle"):
            pmid = art_elem.findtext(".//MedlineCitation/PMID", default="")
            title = "".join(art_elem.find(".//ArticleTitle").itertext()) if art_elem.find(".//ArticleTitle") is not None else ""
            journal = art_elem.findtext(".//Journal/Title", default="")
            year = art_elem.findtext(".//Journal/JournalIssue/PubDate/Year", default="")

            abstract_parts = []
            for ab in art_elem.findall(".//Abstract/AbstractText"):
                label = ab.attrib.get("Label", "")
                text = "".join(ab.itertext()).strip()
                if text:
                    abstract_parts.append(f"{label}: {text}" if label else text)
            abstract_text = "\n".join(abstract_parts)[:2500]

            if pmid:
                articles.append({
                    "id": pmid,
                    "title": title.strip(),
                    "journal": journal.strip(),
                    "year": year.strip(),
                    "abstract": abstract_text,
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
                })
        return articles
    except Exception as e:
        print(f"PubMed fetch error: {e}")
        return []


def fetch_reddit_pain_points(sent_reddit_ids: list, max_results: int = 3) -> list:
    subreddits = ["Endo", "endometriosis"]
    headers = {"User-Agent": "EndocareDailyAgent/2.4 (Educational Health Research Bot)"}
    posts = []

    for sub in subreddits:
        url = f"https://www.reddit.com/r/{sub}/hot.json?limit=12"
        try:
            resp = requests.get(url, headers=headers, timeout=15)
            if resp.status_code != 200:
                continue
            children = resp.json().get("data", {}).get("children", [])
            for child in children:
                data = child.get("data", {})
                pid = data.get("id", "")
                if data.get("stickied") or not pid or pid in sent_reddit_ids:
                    continue
                posts.append({
                    "id": pid,
                    "subreddit": f"r/{sub}",
                    "title": data.get("title", ""),
                    "score": data.get("score", 0),
                    "num_comments": data.get("num_comments", 0),
                })
        except Exception as e:
            print(f"Reddit fetch error ({sub}): {e}")

    posts.sort(key=lambda x: x["num_comments"] + x["score"], reverse=True)
    return posts[:max_results]


def fetch_youtube_video(query: str, sent_video_ids: list) -> dict:
    if not YOUTUBE_API_KEY:
        encoded = urllib.parse.quote(query)
        return {
            "id": "",
            "title": f"جستجوی یوتیوب: {query}",
            "url": f"https://www.youtube.com/results?search_query={encoded}",
        }

    url = "https://www.googleapis.com/youtube/v3/search"
    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": 10,
        "relevanceLanguage": "en",
        "key": YOUTUBE_API_KEY,
    }
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        items = resp.json().get("items", [])
        for item in items:
            vid_id = item["id"].get("videoId", "")
            if vid_id and vid_id not in sent_video_ids:
                return {
                    "id": vid_id,
                    "title": item["snippet"]["title"],
                    "url": f"https://www.youtube.com/watch?v={vid_id}",
                }
    except Exception as e:
        print(f"YouTube fetch error: {e}")

    encoded = urllib.parse.quote(query)
    return {
        "id": "",
        "title": f"جستجوی یوتیوب: {query}",
        "url": f"https://www.youtube.com/results?search_query={encoded}",
    }


def fetch_yoga_pose_image(yoga_english_name: str, yoga_image_prompt: str) -> bytes | None:
    """دریافت تصویر حرکت یوگا از Wikimedia Commons (رایگان) یا تولید تصویر آموزشی در صورت نبودن"""
    headers = {"User-Agent": "EndocareDailyAgent/2.4 (Health Educational Bot)"}

    # ۱. جستجوی تصویر واقعی و آموزشی در Wikimedia Commons
    try:
        wiki_url = "https://commons.wikimedia.org/w/api.php"
        params = {
            "action": "query",
            "generator": "search",
            "gsrsearch": f"{yoga_english_name} yoga pose",
            "gsrnamespace": 6,
            "gsrlimit": 5,
            "prop": "imageinfo",
            "iiprop": "url|mime",
            "iiurlwidth": 900,
            "format": "json",
        }
        resp = requests.get(wiki_url, params=params, headers=headers, timeout=15)
        if resp.ok:
            pages = resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                info = page.get("imageinfo", [{}])[0]
                mime = info.get("mime", "")
                img_url = info.get("thumburl") or info.get("url")
                if img_url and mime in ("image/jpeg", "image/png"):
                    img_resp = requests.get(img_url, headers=headers, timeout=20)
                    if img_resp.ok and len(img_resp.content) > 5000:
                        return img_resp.content
    except Exception as e:
        print(f"Wikimedia yoga image error: {e}")

    # ۲. روش جایگزین رایگان: تولید تصویر آموزشی تمیز و مینیمال
    try:
        prompt = yoga_image_prompt or f"clean minimalist flat vector medical illustration of a woman doing {yoga_english_name} restorative yoga pose on a yoga mat, calm soft pastel colors, educational diagram, white background"
        encoded = urllib.parse.quote(prompt)
        gen_url = f"https://image.pollinations.ai/prompt/{encoded}?width=800&height=600&nologo=true"
        gen_resp = requests.get(gen_url, timeout=35)
        if gen_resp.ok and "image" in gen_resp.headers.get("Content-Type", ""):
            return gen_resp.content
    except Exception as e:
        print(f"Fallback yoga image generation error: {e}")

    return None


def generate_daily_package(
    articles: list,
    reddit_posts: list,
    med_video: dict,
    sub_video: dict,
    history: dict,
    today_strategy: str,
    smart_status: dict,
    is_friday: bool,
) -> dict:
    client = genai.Client(api_key=GEMINI_API_KEY)

    friday_json_field = (
        '"friday_bonus_message": "پیام ویژه جمعه: لیست خرید هفتگی + برنامه ضبط یکجای یوتیوب با خط‌بندی تمیز",'
        if is_friday
        else '"friday_bonus_message": "",'
    )

    system_instruction = f"""
شما دو نقش کاملاً تخصصی دارید:
1. متخصص مدیریت و پایش بیماری آندومتریوز (با استاندارد مدل پزشکی Endocare).
2. استراتژیست ارشد رشد و مانیتایز سریع کانال‌های یوتیوب (YPP) و اینستاگرام در حوزه سلامت.

وضعیت امروز:
{smart_status["instruction"]}

قوانین الزامی نگارش و زیبایی متن در تلگرام (بسیار مهم):
- برای رفتن به خط جدید فقط از \\n استفاده کنید. اکیداً از <br> یا <p> استفاده نکنید.
- بین هر بخش یک خط جداکننده کوتاه (━━━━━━━━━━) بگذارید.
- فقط از این تگ‌های HTML استفاده کنید: <b>...</b>، <i>...</i>، <code>...</code> و <a href="URL">متن</a>.
- لینک مقالات PubMed را فقط در بخش ۱ (تازه‌های علمی) قرار دهید.

قوانین الزامی علمی و محتوایی:
1. در بخش ۱ (تازه‌های علمی): بر اساس متن چکیده (Abstract) واقعی مقالات PubMed، یک **ترجمه و چکیده فارسی دقیق و خوانا** شامل «هدف پژوهش»، «یافته‌های کلیدی» و «کاربرد عملی برای بیمار» بنویسید.
2. هر روز مطالب ۱۰۰٪ جدید تولید کنید و هیچ موردی از تاریخچه تکرار نشود.
3. کنار هر بخش برچسب سطح شواهد بگذارید: 🟢 تاییدشده علمی | 🟡 مکمل و حمایتی | 🟠 صرفاً آرامش‌بخش.
4. در یوگا فقط حرکات ترمیمی (Restorative) و تنفس دیافراگمی بدهید و نام دقیق انگلیسی حرکت یوگا (مثلاً Balasana یا Supta Baddha Konasana یا Viparita Karani) را در فیلد جداگانه برگردانید تا عکس آن ارسال شود.
5. در دمنوش‌ها مکانیسم اثر و هشدار تداخل دارویی و فیتواستروژن‌ها را ذکر کنید.
6. در سابلیمینال شفاف بنویسید مدرک علمی درمانی ندارد و صرفاً آرامش‌بخش است.
"""

    user_prompt = f"""
استراتژی مانیتایز امروز:
{today_strategy}

دغدغه‌ها و سوالات داغ امروز بیماران در Reddit:
{json.dumps(reddit_posts, ensure_ascii=False, indent=2)}

مقالات جدید PubMed به همراه متن چکیده (Abstract):
{json.dumps(articles, ensure_ascii=False, indent=2)}

ویدئوی مدیتیشن پیشنهادی:
{json.dumps(med_video, ensure_ascii=False)}

ویدئوی سابلیمینال/آرام‌سازی:
{json.dumps(sub_video, ensure_ascii=False)}

تاریخچه موارد ارسال‌شده قبلی (هیچ‌کدام نباید تکرار شوند):
رسپی‌های غذا: {history.get("sent_recipes", [])}
نان‌های بدون گلوتن: {history.get("sent_breads", [])}
دمنوش‌ها: {history.get("sent_teas", [])}
تمرین‌های یوگا: {history.get("sent_yoga", [])}
موضوعات تولید محتوا: {history.get("sent_content_topics", [])}

خروجی را دقیقاً در قالب یک آبجکت JSON با کلیدهای زیر برگردان:
{{
  "medical_message": "پیام اول تلگرام (بسته مراقبتی روزانه Endocare) با چیدمان تمیز شامل ۶ بخش:\n۱. تازه‌های علمی (ترجمه و چکیده فارسی دقیق از Abstract مقالات امروز شامل هدف، یافته‌ها و نتیجه کاربردی + لینک PubMed)\n۲. تغذیه ضدالتهاب و رسپی کامل\n۳. نان بدون گلوتن امروز\n۴. ورزش و یوگای ایمن محافظت از تخمدان (توضیح کامل + هشدار کیست > ۵ سانت)\n۵. دمنوش و گیاه دارویی با هشدارها\n۶. مدیتیشن و آرام‌سازی ذهن (با لینک یوتیوب)",
  "yoga_caption": "کپشن کوتاه و خوانا به فارسی (حداکثر ۶۰۰ کاراکتر) برای عکس حرکت یوگای امروز شامل نام فارسی و انگلیسی حرکت، ۳ گام کوتاه اجرا و هشدار ایمنی تخمدان",
  "yoga_english_name": "نام استاندارد انگلیسی حرکت یوگای امروز برای جستجوی عکس (مثلاً Supta Baddha Konasana یا Balasana یا Viparita Karani)",
  "yoga_image_prompt": "پرامپت انگلیسی کوتاه برای تصویر آموزشی مینیمال همین حرکت یوگا",
  "youtube_monetization_message": "پیام دوم تلگرام (🚀 استودیو مانیتایز سریع یوتیوب و اینستاگرام) شامل: ۱. فرمت و هدف امروز، ۲. ۳ عنوان کلیک‌خور + ایده تامبنیل، ۳. مهندسی ۳۰ ثانیه اول و حلقه باز، ۴. نقشه سناریو + جمله ۲۰ ثانیه آخر، ۵. بسته سئو، ۶. پرامپت انگلیسی آماده کپی داخل تگ <code>، ۷. نسخه ریلز/شورتس + چک‌لیست ضد دلار زرد (YMYL)",
  {friday_json_field}
  "recipe_name": "نام کوتاه رسپی غذای امروز",
  "bread_name": "نام کوتاه نان بدون گلوتن امروز",
  "tea_name": "نام کوتاه دمنوش امروز",
  "yoga_name": "نام کوتاه تمرین یوگای امروز",
  "content_topic": "عنوان کوتاه موضوع تولید محتوای امروز"
}}
"""

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            temperature=0.7,
        ),
    )
    return json.loads(response.text)


def append_to_archive(date_str: str, result: dict, status_label: str) -> None:
    header = "# 🗂 بانک محتوا و آرشیو روزانه Endocare\n\n"
    if not os.path.exists(ARCHIVE_FILE):
        with open(ARCHIVE_FILE, "w", encoding="utf-8") as f:
            f.write(header)

    entry = (
        f"## 📅 {date_str} ({status_label})\n"
        f"- **غذای ضدالتهاب:** {result.get('recipe_name', '-')}\n"
        f"- **نان بدون گلوتن:** {result.get('bread_name', '-')}\n"
        f"- **دمنوش:** {result.get('tea_name', '-')}\n"
        f"- **یوگا:** {result.get('yoga_name', '-')} ({result.get('yoga_english_name', '-')})\n"
        f"- **موضوع یوتیوب/اینستاگرام:** {result.get('content_topic', '-')}\n\n"
        f"---\n\n"
    )
    with open(ARCHIVE_FILE, "a", encoding="utf-8") as f:
        f.write(entry)


def send_telegram_message(text: str) -> None:
    if not text or not text.strip():
        return
    text = clean_telegram_html(text)
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    max_len = 3900
    chunks = []

    while len(text) > max_len:
        split_idx = text.rfind("\n\n", 0, max_len)
        if split_idx == -1:
            split_idx = text.rfind("\n", 0, max_len)
        if split_idx == -1:
            split_idx = max_len
        chunks.append(text[:split_idx].strip())
        text = text[split_idx:].strip()
    if text:
        chunks.append(text)

    for chunk in chunks:
        payload = {
            "chat_id": TELEGRAM_CHAT_ID,
            "text": chunk,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        resp = requests.post(url, json=payload, timeout=20)
        if not resp.ok:
            print(f"Telegram HTML error ({resp.text}), retrying with stripped tags...")
            payload["text"] = re.sub(r"<[^>]+>", "", chunk)
            payload.pop("parse_mode")
            resp = requests.post(url, json=payload, timeout=20)
            resp.raise_for_status()
        time.sleep(1)


def send_telegram_photo(image_bytes: bytes, caption: str) -> None:
    """ارسال عکس حرکت یوگا با کپشن فارسی به تلگرام"""
    if not image_bytes:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendPhoto"
    clean_caption = clean_telegram_html(caption)[:1000]
    files = {"photo": ("yoga_pose.jpg", image_bytes, "image/jpeg")}
    data = {
        "chat_id": TELEGRAM_CHAT_ID,
        "caption": clean_caption,
        "parse_mode": "HTML",
    }
    resp = requests.post(url, data=data, files=files, timeout=25)
    if not resp.ok:
        print(f"Telegram photo HTML error ({resp.text}), retrying plain caption...")
        data["caption"] = re.sub(r"<[^>]+>", "", clean_caption)
        data.pop("parse_mode")
        resp = requests.post(url, data=data, files=files, timeout=25)
        resp.raise_for_status()
    time.sleep(1)


def main():
    history = load_history()

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    date_str = now_utc.strftime("%Y-%m-%d")
    weekday = now_utc.weekday()
    is_friday = (weekday == 4)
    today_strategy = WEEKLY_MONETIZATION_STRATEGY.get(weekday, WEEKLY_MONETIZATION_STRATEGY[0])

    smart_status = determine_smart_status()
    print(f"Date: {date_str} | Status: {smart_status['label']} | Friday Bonus: {is_friday}")

    print("Fetching PubMed articles with full abstracts...")
    articles = fetch_pubmed_articles(history.get("sent_pubmed_ids", []), max_results=2)

    print("Fetching Reddit patient pain points...")
    reddit_posts = fetch_reddit_pain_points(history.get("sent_reddit_ids", []), max_results=3)

    print("Fetching YouTube links...")
    med_video = fetch_youtube_video(random.choice(MEDITATION_QUERIES), history.get("sent_video_ids", []))
    sub_video = fetch_youtube_video(random.choice(SUBLIMINAL_QUERIES), history.get("sent_video_ids", []))

    print("Generating smart Endocare + YouTube Monetization package...")
    result = generate_daily_package(
        articles=articles,
        reddit_posts=reddit_posts,
        med_video=med_video,
        sub_video=sub_video,
        history=history,
        today_strategy=today_strategy,
        smart_status=smart_status,
        is_friday=is_friday,
    )

    print("Sending medical package to Telegram...")
    send_telegram_message(result["medical_message"])

    # دریافت و ارسال عکس حرکت یوگای امروز
    yoga_eng = result.get("yoga_english_name", "Balasana")
    yoga_prompt = result.get("yoga_image_prompt", "")
    print(f"Fetching yoga pose image for: {yoga_eng}...")
    yoga_img = fetch_yoga_pose_image(yoga_eng, yoga_prompt)
    if yoga_img:
        print("Sending yoga pose photo to Telegram...")
        send_telegram_photo(yoga_img, result.get("yoga_caption", f"🧘‍♀️ حرکت یوگای امروز: {result.get('yoga_name', yoga_eng)}"))

    print("Sending YouTube monetization studio to Telegram...")
    send_telegram_message(result["youtube_monetization_message"])

    if is_friday and result.get("friday_bonus_message"):
        send_telegram_message(result["friday_bonus_message"])

    for art in articles:
        if art["id"] not in history["sent_pubmed_ids"]:
            history["sent_pubmed_ids"].append(art["id"])

    for post in reddit_posts:
        if post["id"] not in history["sent_reddit_ids"]:
            history["sent_reddit_ids"].append(post["id"])

    for vid in (med_video, sub_video):
        if vid.get("id") and vid["id"] not in history["sent_video_ids"]:
            history["sent_video_ids"].append(vid["id"])

    for field, hist_key in [
        ("recipe_name", "sent_recipes"),
        ("bread_name", "sent_breads"),
        ("tea_name", "sent_teas"),
        ("yoga_name", "sent_yoga"),
        ("content_topic", "sent_content_topics"),
    ]:
        if result.get(field):
            history[hist_key].append(result[field])

    save_history(history)
    append_to_archive(date_str, result, smart_status["label"])
    print("Done! All messages, yoga photo, history, and content_bank.md updated.")


if __name__ == "__main__":
    main()
