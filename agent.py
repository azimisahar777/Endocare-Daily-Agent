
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

    system_instruc
