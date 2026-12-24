import os
import re
import json
import time
import random
import datetime
import urllib.parse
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
    # تبدیل تگ‌های شکست خط و پاراگراف به خط جدید واقعی
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p>\s*<p[^>]*>", "\n\n", text)
    text = re.sub(r"(?i)</?p[^>]*>", "\n", text)
    text = re.sub(r"(?i)</?div[^>]*>", "\n", text)

    # تبدیل تگ‌های لیست به بولت‌پوینت
    text = re.sub(r"(?i)<li[^>]*>", "\n• ", text)
    text = re.sub(r"(?i)</li>", "", text)
    text = re.sub(r"(?i)</?[uo]l[^>]*>", "\n", text)

    # تبدیل تگ‌های معادل بولد و ایتالیک
    text = re.sub(r"(?i)<strong[^>]*>", "<b>", text)
    text = re.sub(r"(?i)</strong>", "</b>", text)
    text = re.sub(r"(?i)<em[^>]*>", "<i>", text)
    text = re.sub(r"(?i)</em>", "</i>", text)
    text = re.sub(r"(?i)<h[1-6][^>]*>", "\n<b>", text)
    text = re.sub(r"(?i)</h[1-6]>", "</b>\n", text)

    # حذف هر تگ HTML دیگری غیر از تگ‌های مجاز تلگرام (b, i, u, s, code, pre, a)
    text = re.sub(r"(?i)<(?!/?(?:b|i|u|s|code|pre)\b|/?a\b)[^>]+>", "", text)

    # حذف خطوط خالی بیش از حد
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
    """تعیین خودکار وضعیت روز بر اساس پیام تلگرام"""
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


def fetch_pubmed_articles(sent_ids: list, max_results: int = 3) -> list:
    search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    params = {
        "db": "pubmed",
        "term": "endometriosis[Title/Abstract]",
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

        summary_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
        sum_resp = requests.get(
            summary_url,
            params={"db": "pubmed", "id": ",".join(new_ids), "retmode": "json"},
            timeout=20,
        )
        sum_resp.raise_for_status()
        result_data = sum_resp.json().get("result", {})

        articles = []
        for pid in new_ids:
            item = result_data.get(pid, {})
            if item:
                articles.append({
                    "id": pid,
                    "title": item.get("title", ""),
                    "source": item.get("source", ""),
                    "pubdate": item.get("pubdate", ""),
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{pid}/",
                })
        return articles
    except Exception as e:
        print(f"PubMed fetch error: {e}")
        return []


def fetch_reddit_pain_points(sent_reddit_ids: list, max_results: int = 3) -> list:
    subreddits = ["Endo", "endometriosis"]
    headers = {"User-Agent": "EndocareDailyAgent/2.3 (Educational Health Research Bot)"}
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
        '"friday_bonus_message": "پیام سوم تلگرام (📦 بسته ویژه جمعه: لیست خرید هفتگی + برنامه ضبط یکجای یوتیوب) با خط‌بندی تمیز و بولت‌پوینت",'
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
- برای رفتن به خط جدید فقط از کاراکتر \\n استفاده کنید. اکیداً از <br> یا <p> استفاده نکنید.
- بین هر بخش یک خط جداکننده کوتاه (━━━━━━━━━━) و فاصله خالی بگذارید تا متن در موبایل بسیار خوانا و شیک باشد.
- فقط از این تگ‌های HTML استفاده کنید: <b>...</b> برای تیترها، <i>...</i> برای هشدارها، <code>...</code> برای پرامپت‌های انگلیسی (تا با یک کلیک کپی شوند)، و <a href="URL">متن لینک</a> برای لینک‌ها.
- لینک مقالات PubMed را فقط و فقط در بخش ۱ (تازه‌های علمی) قرار دهید و هرگز لینک مقاله را روی رسپی غذا، نان، یوگا یا دمنوش نگذارید.

قوانین الزامی ایمنی، علمی و مانیتایز:
1. در ابتدای پیام اول، وضعیت امروز ({smart_status["label"]}) را نمایش دهید و یادآوری کوتاه کنید که هر زمان درد داشتند کلمه «درد» را در همین چت بفرستند.
2. هر روز مطالب ۱۰۰٪ جدید تولید کنید و هیچ موردی از تاریخچه تکرار نشود.
3. کنار هر بخش برچسب سطح شواهد بگذارید: 🟢 تاییدشده علمی | 🟡 مکمل و حمایتی | 🟠 صرفاً آرامش‌بخش.
4. در یوگا فقط حرکات ترمیمی (Restorative) و تنفس دیافراگمی بدهید و هشدار کیست بزرگ‌تر از ۵ سانتی‌متر را ذکر کنید.
5. در دمنوش‌ها مکانیسم اثر و هشدار تداخل دارویی و فیتواستروژن‌ها را ذکر کنید.
6. در سابلیمینال شفاف بنویسید مدرک علمی درمانی ندارد و صرفاً آرامش‌بخش است.
7. در بخش مانیتایز یوتیوب از دغدغه‌های واقعی بیماران در Reddit استفاده کنید، پرامپت انگلیسی تامبنیل و B-Roll را داخل تگ <code> قرار دهید و چک‌لیست ضد دلار زرد (YMYL) را درج کنید.
"""

    user_prompt = f"""
استراتژی مانیتایز امروز:
{today_strategy}

دغدغه‌ها و سوالات داغ امروز بیماران در Reddit:
{json.dumps(reddit_posts, ensure_ascii=False, indent=2)}

مقالات جدید PubMed:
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
  "medical_message": "پیام اول تلگرام (بسته مراقبتی روزانه Endocare) با چیدمان بسیار تمیز، ایموجی، بولت‌پوینت (•) و خط جداکننده شامل ۶ بخش: ۱. تازه‌های علمی و متدهای جدید (با لینک PubMed)، ۲. تغذیه ضدالتهاب و رسپی کامل، ۳. نان بدون گلوتن امروز، ۴. ورزش و یوگای ایمن، ۵. دمنوش و گیاه دارویی با هشدارها، ۶. مدیتیشن و آرام‌سازی ذهن (با لینک یوتیوب)",
  "youtube_monetization_message": "پیام دوم تلگرام (🚀 استودیو مانیتایز سریع یوتیوب و اینستاگرام) با چیدمان بسیار تمیز و خوانا شامل:\n🎯 ۱. فرمت و هدف امروز\n🔥 ۲. ۳ عنوان کلیک‌خور (تست A/B) + ایده تامبنیل\n⏱ ۳. مهندسی ۳۰ ثانیه اول (Hook) و حلقه باز (Open Loop)\n📋 ۴. نقشه سناریو + جمله ۲۰ ثانیه آخر (End-Screen Bridge)\n🔍 ۵. بسته سئو (۵ کلمه کلیدی + ۲ خط اول Description)\n🎨 ۶. پرامپت انگلیسی آماده کپی (داخل تگ <code>) برای تامبنیل و B-Roll\n📱 ۷. نسخه کوتاه ریلز/شورتس + 🛡 چک‌لیست ضد دلار زرد (YMYL)",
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
        f"- **یوگا:** {result.get('yoga_name', '-')}\n"
        f"- **موضوع یوتیوب/اینستاگرام:** {result.get('content_topic', '-')}\n\n"
        f"---\n\n"
    )
    with open(ARCHIVE_FILE, "a", encoding="utf-8") as f:
        f.write(entry)


def send_telegram_message(text: str) -> None:
    if not text or not text.strip():
        return

    # پاک‌سازی قطعی تگ‌های غیرمجاز مثل <br> قبل از ارسال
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
            plain = re.sub(r"<[^>]+>", "", chunk)
            payload["text"] = plain
            payload.pop("parse_mode")
            resp = requests.post(url, json=payload, timeout=20)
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

    print("Fetching PubMed articles...")
    articles = fetch_pubmed_articles(history.get("sent_pubmed_ids", []), max_results=3)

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

    print("Sending messages to Telegram...")
    send_telegram_message(result["medical_message"])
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
    print("Done! All messages sent, history and content_bank.md updated.")


if __name__ == "__main__":
    main()
