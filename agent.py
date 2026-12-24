import os
import json
import time
import random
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

# تنوع در عبارات جستجوی یوتیوب برای جلوگیری از تکرار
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


def load_history() -> dict:
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        for key, val in DEFAULT_HISTORY.items():
            data.setdefault(key, val)
        return data
    return {k: list(v) for k, v in DEFAULT_HISTORY.items()}


def save_history(history: dict) -> None:
    # نگهداری ۹۰ مورد آخر برای جلوگیری از تکرار تا ۳ ماه
    for key in history:
        history[key] = history[key][-90:]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def fetch_pubmed_articles(sent_ids: list, max_results: int = 3) -> list:
    """دریافت جدیدترین مقالات علمی تکراری‌نشده آندومتریوز از PubMed"""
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


def generate_daily_package(articles: list, med_video: dict, sub_video: dict, history: dict) -> dict:
    """تولید بسته روزانه پزشکی Endocare + بسته استراتژی تولید محتوای اینستاگرام و یوتیوب"""
    client = genai.Client(api_key=GEMINI_API_KEY)

    system_instruction = """
شما دو نقش تخصصی دارید:
1. متخصص مدیریت و پایش بیماری آندومتریوز (با استاندارد مدل پزشکی Endocare).
2. استراتژیست حرفه‌ای تولید محتوای سلامت در اینستاگرام (Reels / Carousel) و یوتیوب (Shorts / Long-form).

قوانین الزامی ایمنی، علمی و ضدتکرار:
1. هر روز باید مطالب ۱۰۰٪ جدید تولید کنید. اکیداً از تکرار هرگونه رسپی غذا، نان بدون گلوتن، دمنوش، تمرین یوگا یا موضوع تولید محتوا که در لیست تاریخچه (History) آمده خودداری کنید.
2. کنار هر توصیه پزشکی، تغذیه‌ای یا گیاهی یکی از برچسب‌های سطح شواهد را بگذارید:
   - 🟢 تاییدشده علمی
   - 🟡 مکمل و حمایتی
   - 🟠 صرفاً آرامش‌بخش (بدون پشتوانه درمانی)
3. در بخش یوگای محافظت از تخمدان: فقط حرکات ترمیمی (Restorative)، تنفس دیافراگمی و رهاسازی ملایم کف لگن بدهید. از تجویز پیچش‌های عمیق شکمی (Deep Twists) و وارونگی‌های شدید خودداری کنید و یادآوری کنید در صورت وجود کیست آندومتریومای بزرگ‌تر از ۵ سانتی‌متر، قبل از تمرین با پزشک مشورت شود.
4. در بخش دمنوش و گیاهان دارویی: مکانیسم اثر روی درد و هشدار تداخل دارویی (به‌ویژه با داروهای هورمونی یا رقیق‌کننده‌ها و پرهیز از فیتواستروژن‌های بالا مثل رازیانه در موارد حساس) را ذکر کنید.
5. در بخش سابلیمینال: به صراحت بنویسید که هیچ مدرک علمی برای درمان بافت یا کیست آندومتریوز با سابلیمینال وجود ندارد و این لینک صرفاً برای آرام‌سازی ذهن و کاهش استرس است.
6. در بخش تولید محتوا (اینستاگرام و یوتیوب): ایده‌ها باید کاملاً کاربردی، جذاب، قابل اجرا، دارای قلاب قوی (Hook) در ۳ ثانیه اول، سناریوی کوتاه و بدون ادعاهای دروغین پزشکی باشند تا هم الگوریتم را جذب کنند و هم اعتبار علمی پیج حفظ شود.
7. برای قالب‌بندی متن تلگرام فقط از تگ‌های ساده HTML مجاز در تلگرام استفاده کنید: <b>، <i>، <a href="...">...</a> و از تگ‌های <br> یا <p> یا Markdown استفاده نکنید.
"""

    user_prompt = f"""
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
  "content_studio_message": "پیام دوم تلگرام (🎬 استودیو تولید محتوای امروز برای اینستاگرام و یوتیوب) به فارسی با HTML ساده تلگرام شامل:\n📱 ۱. ایده ریلز اینستاگرام (قلاب ۳ ثانیه اول، سناریوی گام‌به‌گام ۳۰ تا ۴۵ ثانیه‌ای، متن روی تصویر، کپشن و کال‌تو‌اکشن، و ۵ هشتگ مرتبط)\n▶️ ۲. ایده ویدئوی یوتیوب (عنوان کلیک‌خور و سئوشده، ایده دقیق تامبنیل، و ساختار ۳ بخش اصلی ویدئو)\n💡 ۳. یک نکته الگوریتمی یا اجرایی برای رشد بیشتر پیج و کانال سلامت",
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

    print("Fetching new PubMed articles...")
    articles = fetch_pubmed_articles(history.get("sent_pubmed_ids", []), max_results=3)

    print("Fetching new YouTube links...")
    med_query = random.choice(MEDITATION_QUERIES)
    sub_query = random.choice(SUBLIMINAL_QUERIES)
    med_video = fetch_youtube_video(med_query, history.get("sent_video_ids", []))
    sub_video = fetch_youtube_video(sub_query, history.get("sent_video_ids", []))

    print("Generating Endocare + Content Studio package with Gemini...")
    result = generate_daily_package(articles, med_video, sub_video, history)

    print("Sending medical package to Telegram...")
    send_telegram_message(result["medical_message"])

    print("Sending content studio guide to Telegram...")
    send_telegram_message(result["content_studio_message"])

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
