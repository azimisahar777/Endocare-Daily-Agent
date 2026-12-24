import os
import json
import time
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


def load_history() -> dict:
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "sent_pubmed_ids": [],
        "sent_recipes": [],
        "sent_breads": [],
        "sent_teas": [],
    }


def save_history(history: dict) -> None:
    # نگهداری فقط ۳۰ مورد آخر برای سبک ماندن فایل و پرامپت
    for key in history:
        history[key] = history[key][-30:]
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


def fetch_pubmed_articles(sent_ids: list, max_results: int = 5) -> list:
    """دریافت جدیدترین مقالات علمی آندومتریوز از PubMed"""
    search_url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    params = {
        "db": "pubmed",
        "term": "endometriosis[Title/Abstract]",
        "retmax": 15,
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


def fetch_youtube_video(query: str) -> dict:
    """جستجوی ویدئو در یوتیوب (در صورت نبود API Key، لینک جستجو برمی‌گرداند)"""
    if not YOUTUBE_API_KEY:
        encoded = urllib.parse.quote(query)
        return {
            "title": f"جستجوی یوتیوب: {query}",
            "url": f"https://www.youtube.com/results?search_query={encoded}",
        }

    url = "https://www.googleapis.com/youtube/v3/search"
    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": 1,
        "relevanceLanguage": "en",
        "key": YOUTUBE_API_KEY,
    }
    try:
        resp = requests.get(url, params=params, timeout=15)
        resp.raise_for_status()
        items = resp.json().get("items", [])
        if items:
            vid_id = items[0]["id"]["videoId"]
            title = items[0]["snippet"]["title"]
            return {
                "title": title,
                "url": f"https://www.youtube.com/watch?v={vid_id}",
            }
    except Exception as e:
        print(f"YouTube fetch error: {e}")

    encoded = urllib.parse.quote(query)
    return {
        "title": f"جستجوی یوتیوب: {query}",
        "url": f"https://www.youtube.com/results?search_query={encoded}",
    }


def generate_daily_package(articles: list, med_video: dict, sub_video: dict, history: dict) -> dict:
    """تولید بسته روزانه با استاندارد مدل پزشکی Endocare توسط Gemini"""
    client = genai.Client(api_key=GEMINI_API_KEY)

    system_instruction = """
شما یک ایجنت تخصصی مدیریت و پایش بیماری آندومتریوز (با استاندارد مدل پزشکی Endocare) هستید.
وظیفه شما تولید یک بسته مراقبتی روزانه به زبان فارسی روان، دقیق، علمی و کاملاً امن برای ارسال در تلگرام است.

قوانین الزامی ایمنی و علمی:
1. کنار هر توصیه پزشکی، تغذیه‌ای یا گیاهی یکی از برچسب‌های سطح شواهد را بگذارید:
   - 🟢 تاییدشده علمی
   - 🟡 مکمل و حمایتی
   - 🟠 صرفاً آرامش‌بخش (بدون پشتوانه درمانی)
2. در بخش یوگای محافظت از تخمدان: فقط حرکات ترمیمی (Restorative)، تنفس دیافراگمی و رهاسازی ملایم کف لگن بدهید. از تجویز پیچش‌های عمیق شکمی (Deep Twists) و وارونگی‌های شدید خودداری کنید و یادآوری کنید در صورت وجود کیست آندومتریومای بزرگ‌تر از ۵ سانتی‌متر، قبل از تمرین با پزشک مشورت شود.
3. در بخش دمنوش و گیاهان دارویی: مکانیسم اثر روی درد و هشدار تداخل دارویی (به‌ویژه با داروهای هورمونی یا رقیق‌کننده‌ها و پرهیز از فیتواستروژن‌های بالا مثل رازیانه در موارد حساس) را ذکر کنید.
4. در بخش سابلیمینال: به صراحت و شفافیت بنویسید که هیچ مدرک علمی برای درمان بافت یا کیست آندومتریوز با سابلیمینال وجود ندارد و این لینک صرفاً برای آرام‌سازی ذهن و کاهش استرس است.
5. برای قالب‌بندی متن تلگرام فقط از تگ‌های ساده HTML مجاز در تلگرام استفاده کنید: <b>، <i>، <a href="...">...</a> و از تگ‌های <br> یا <p> یا Markdown استفاده نکنید.
6. از تکرار رسپی‌ها، نان‌ها و دمنوش‌های موجود در تاریخچه خودداری کنید.
"""

    user_prompt = f"""
اطلاعات ورودی امروز:
- مقالات جدید PubMed:
{json.dumps(articles, ensure_ascii=False, indent=2)}

- ویدئوی مدیتیشن پیشنهادی:
{json.dumps(med_video, ensure_ascii=False)}

- ویدئوی سابلیمینال/آرام‌سازی:
{json.dumps(sub_video, ensure_ascii=False)}

- تاریخچه موارد ارسال‌شده قبلی (تکرار نشوند):
رسپی‌های غذا: {history.get("sent_recipes", [])}
نان‌های بدون گلوتن: {history.get("sent_breads", [])}
دمنوش‌ها: {history.get("sent_teas", [])}

خروجی را دقیقاً در قالب یک آبجکت JSON با کلیدهای زیر برگردان:
{{
  "telegram_message": "متن کامل و ساختاریافته روزانه به فارسی با HTML ساده تلگرام شامل ۶ بخش: ۱. تازه‌های علمی و متدهای جدید (با لینک PubMed)، ۲. تغذیه ضدالتهاب و رسپی کامل امروز، ۳. رسپی جداگانه نان بدون گلوتن امروز، ۴. ورزش و یوگای ایمن محافظت از تخمدان، ۵. دمنوش و گیاه دارویی امروز با هشدارها، ۶. مدیتیشن و آرام‌سازی ذهن (با لینک‌ها و برچسب شفافیت علمی)",
  "recipe_name": "نام کوتاه رسپی غذای امروز",
  "bread_name": "نام کوتاه نان بدون گلوتن امروز",
  "tea_name": "نام کوتاه دمنوش امروز"
}}
"""

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            temperature=0.6,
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

    print("Fetching PubMed articles...")
    articles = fetch_pubmed_articles(history.get("sent_pubmed_ids", []), max_results=3)

    print("Fetching YouTube links...")
    med_video = fetch_youtube_video("endometriosis pelvic pain relief guided meditation")
    sub_video = fetch_youtube_video("endometriosis healing relaxation subliminal")

    print("Generating Endocare daily package with Gemini...")
    result = generate_daily_package(articles, med_video, sub_video, history)

    print("Sending to Telegram...")
    send_telegram_message(result["telegram_message"])

    # به‌روزرسانی حافظه برای جلوگیری از تکرار
    for art in articles:
        if art["id"] not in history["sent_pubmed_ids"]:
            history["sent_pubmed_ids"].append(art["id"])

    if result.get("recipe_name"):
        history["sent_recipes"].append(result["recipe_name"])
    if result.get("bread_name"):
        history["sent_breads"].append(result["bread_name"])
    if result.get("tea_name"):
        history["sent_teas"].append(result["tea_name"])

    save_history(history)
    print("Done! Daily Endocare package sent and history updated.")


if __name__ == "__main__":
    main()
