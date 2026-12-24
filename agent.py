import os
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

DEFAULT_HISTORY = {
    "sent_pubmed_ids": [],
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

# استراتژی چرخشی ۷ روزه برای رسیدن سریع به ۱۰۰۰ سابسکرایبر و ۴۰۰۰ ساعت واچ‌تایم
WEEKLY_MONETIZATION_STRATEGY = {
    0: "دوشنبه — ویدئوی بلند سئومحور (۸ تا ۱۲ دقیقه): هدف جذب ۴۰۰۰ ساعت واچ‌تایم از طریق جستجوی مستقیم کاربران در یوتیوب (Evergreen Search)",
    1: "سه‌شنبه — یوتیوب شورتس + ریلز وایرال (۴۵ ثانیه): هدف جذب سریع سابسکرایبر جدید با قلاب شوکه‌کننده و علمی (باور غلط vs حقیقت علمی)",
    2: "چهارشنبه — ویدئوی عملی و آموزشی (آشپزی ضدالتهاب / نان بدون گلوتن یا روتین یوگا): هدف نرخ ذخیره و اشتراک‌گذاری بالا + افزایش واچ‌تایم",
    3: "پنج‌شنبه — شورتس داستانی و همدلانه (Storytelling / Pain Point): هدف درگیری عاطفی بالا و گرفتن کامنت زیاد برای فعال شدن الگوریتم پیشنهاد (Browse)",
    4: "جمعه — ویدئوی بلند تحلیلی (ترجمه و ساده‌سازی جدیدترین مقاله یا متد روز): هدف ساخت اعتبار تخصصی کانال و جذب مخاطب وفادار (High RPM)",
    5: "شنبه — ویدئوی لیست‌محور / اشتباهات رایج (مثلاً ۵ اشتباه که درد آندومتریوز را بدتر می‌کند): بهترین فرمت برای نرخ کلیک (CTR) بسیار بالا",
    6: "یکشنبه — بسته تعامل و پلی‌لیست‌سازی (ایده پست کامیونیتی نظرسنجی + استراتژی اتصال ویدئوها به هم برای Binge-Watching و جهش واچ‌تایم)",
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
    """دریافت جدیدترین مقالات علمی غیرتکراری آندومتریوز از PubMed"""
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
        sum_params = {
            "db": "pubmed",
            "id": ",".join(new_ids),
            "retmode": "json",
        }
        sum_resp = requests.get(summary_url, params=sum_params, timeout=20)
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


def fetch_youtube_video(query: str, sent_video_ids: list) -> dict:
    """جستجوی ویدئوی جدید و غیرتکراری در یوتیوب"""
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
    med_video: dict,
    sub_video: dict,
    history: dict,
    today_strategy: str,
) -> dict:
    """تولید بسته روزانه پزشکی Endocare + استودیو تخصصی مانیتایز سریع یوتیوب و اینستاگرام"""
    client = genai.Client(api_key=GEMINI_API_KEY)

    system_instruction = """
شما دو نقش کاملاً تخصصی دارید:
1. متخصص مدیریت و پایش بیماری آندومتریوز (با استاندارد مدل پزشکی Endocare).
2. استراتژیست ارشد رشد و مانیتایز سریع کانال‌های یوتیوب (YouTube Partner Program - YPP) و اینستاگرام در حوزه سلامت.

قوانین الزامی ایمنی، علمی و مانیتایز:
1. هر روز مطالب ۱۰۰٪ جدید تولید کنید. اکیداً از تکرار هرگونه رسپی غذا، نان بدون گلوتن، دمنوش، تمرین یوگا یا موضوع تولید محتوای موجود در تاریخچه (History) خودداری کنید.
2. کنار هر توصیه پزشکی، تغذیه‌ای یا گیاهی برچسب سطح شواهد بگذارید:
   - 🟢 تاییدشده علمی
   - 🟡 مکمل و حمایتی
   - 🟠 صرفاً آرامش‌بخش (بدون پشتوانه درمانی)
3. در یوگای محافظت از تخمدان: فقط حرکات ترمیمی (Restorative)، تنفس دیافراگمی و رهاسازی ملایم کف لگن بدهید (بدون پیچش‌های عمیق شکمی و وارونگی‌های شدید) و هشدار کیست بزرگ‌تر از ۵ سانتی‌متر را ذکر کنید.
4. در دمنوش‌ها: مکانیسم اثر و هشدار تداخل دارویی (به‌ویژه داروهای هورمونی و فیتواستروژن‌های بالا مثل رازیانه) را ذکر کنید.
5. در سابلیمینال: شفاف بنویسید که مدرک علمی برای درمان بافت آندومتریوز ندارد و صرفاً آرامش‌بخش است.
6. در بخش مانیتایز یوتیوب:
   - تمرکز کامل روی افزایش CTR (نرخ کلیک)، AVD (میانگین زمان تماشا برای ۴۰۰۰ ساعت واچ‌تایم) و تبدیل بیننده به سابسکرایبر باشد.
   - حتماً هشدار قوانین YMYL یوتیوب (پرهیز از کلمات ممنوعه مثل «درمان قطعی» که باعث دلار زرد یا رد شدن مانیتایز می‌شود) را رعایت و یادآوری کنید.
7. برای قالب‌بندی متن تلگرام فقط از تگ‌های ساده HTML مجاز در تلگرام استفاده کنید: <b>، <i>، <a href="...">...</a> و از تگ‌های <br> یا <p> یا Markdown استفاده نکنید.
"""

    user_prompt = f"""
استراتژی مانیتایز امروز بر اساس روز هفته:
{today_strategy}

اطلاعات ورودی امروز:
- مقالات جدید PubMed:
{json.dumps(articles, ensure_ascii=False, indent=2)}

- ویدئوی مدیتیشن پیشنهادی:
{json.dumps(med_video, ensure_ascii=False)}

- ویدئوی سابلیمینال/آرام‌سازی:
{json.dumps(sub_video, ensure_ascii=False)}

- تاریخچه موارد ارسال‌شده قبلی (هیچ‌کدام نباید تکرار شوند):
رسپی‌های غذا: {history.get("sent_recipes", [])}
نان‌های بدون گلوتن: {history.get("sent_breads", [])}
دمنوش‌ها: {history.get("sent_teas", [])}
تمرین‌های یوگا: {history.get("sent_yoga", [])}
موضوعات تولید محتوا: {history.get("sent_content_topics", [])}

خروجی را دقیقاً در قالب یک آبجکت JSON با کلیدهای زیر برگردان:
{{
  "medical_message": "پیام اول تلگرام (بسته مراقبتی روزانه Endocare) به فارسی با HTML ساده تلگرام شامل ۶ بخش:\n۱. تازه‌های علمی و متدهای جدید (با لینک PubMed)\n۲. تغذیه ضدالتهاب و رسپی کامل امروز\n۳. رسپی جداگانه نان بدون گلوتن امروز\n۴. ورزش و یوگای ایمن محافظت از تخمدان\n۵. دمنوش و گیاه دارویی امروز با هشدارها\n۶. مدیتیشن و آرام‌سازی ذهن (با لینک‌ها و برچسب شفافیت علمی)",
  "youtube_monetization_message": "پیام دوم تلگرام (🚀 استودیو مانیتایز سریع یوتیوب و اینستاگرام — مطابق استراتژی امروز) به فارسی با HTML ساده تلگرام شامل:\n🎯 ۱. فرمت و هدف امروز (واچ‌تایم یا سابسکرایبر)\n🔥 ۲. ۳ عنوان کلیک‌خور برای تست A/B + ایده دقیق تامبنیل (متن حداکثر ۳ کلمه روی تامبنیل + چهره/بصری)\n⏱ ۳. مهندسی ۳۰ ثانیه اول (Hook) و حلقه باز (Open Loop) برای نگه داشتن مخاطب تا پایان ویدئو\n📋 ۴. نقشه سناریوی گام‌به‌گام + جمله دقیق ۲۰ ثانیه آخر (End-Screen Bridge) برای هدایت بیننده به ویدئوی بعدی کانال\n🔍 ۵. بسته سئو (۵ کلمه کلیدی پرجستجو + ۲ خط اول Description آماده کپی)\n📱 ۶. نسخه کوتاه ریلز اینستاگرام/شورتس همین موضوع (قلاب + کپشن کوتاه)\n🛡 ۷. چک‌لیست ضد دلار زرد (کلمات ممنوعه که امروز نباید بگویید تا مانیتایز تایید شود)",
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


def send_telegram_message(text: str) -> None:
    """ارسال پیام به تلگرام با تقسیم خودکار در صورت طولانی بودن (محدودیت ۴۰۹۶ کاراکتر)"""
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
            print(f"Telegram HTML error ({resp.text}), retrying as plain text...")
            payload.pop("parse_mode")
            resp = requests.post(url, json=payload, timeout=20)
            resp.raise_for_status()
        time.sleep(1)


def main():
    history = load_history()

    weekday = datetime.datetime.now(datetime.timezone.utc).weekday()
    today_strategy = WEEKLY_MONETIZATION_STRATEGY.get(weekday, WEEKLY_MONETIZATION_STRATEGY[0])
    print(f"Today's YouTube Strategy: {today_strategy}")

    print("Fetching new PubMed articles...")
    articles = fetch_pubmed_articles(history.get("sent_pubmed_ids", []), max_results=3)

    print("Fetching new YouTube links...")
    med_query = random.choice(MEDITATION_QUERIES)
    sub_query = random.choice(SUBLIMINAL_QUERIES)
    med_video = fetch_youtube_video(med_query, history.get("sent_video_ids", []))
    sub_video = fetch_youtube_video(sub_query, history.get("sent_video_ids", []))

    print("Generating Endocare + YouTube Monetization package with Gemini...")
    result = generate_daily_package(articles, med_video, sub_video, history, today_strategy)

    print("Sending medical package to Telegram...")
    send_telegram_message(result["medical_message"])

    print("Sending YouTube monetization guide to Telegram...")
    send_telegram_message(result["youtube_monetization_message"])

    # به‌روزرسانی کامل حافظه ضدتکرار
    for art in articles:
        if art["id"] not in history["sent_pubmed_ids"]:
            history["sent_pubmed_ids"].append(art["id"])

    for vid in (med_video, sub_video):
        if vid.get("id") and vid["id"] not in history["sent_video_ids"]:
            history["sent_video_ids"].append(vid["id"])

    if result.get("recipe_name"):
        history["sent_recipes"].append(result["recipe_name"])
    if result.get("bread_name"):
        history["sent_breads"].append(result["bread_name"])
    if result.get("tea_name"):
        history["sent_teas"].append(result["tea_name"])
    if result.get("yoga_name"):
        history["sent_yoga"].append(result["yoga_name"])
    if result.get("content_topic"):
        history["sent_content_topics"].append(result["content_topic"])

    save_history(history)
    print("Done! Both daily messages sent and history updated.")


if __name__ == "__main__":
    main()
