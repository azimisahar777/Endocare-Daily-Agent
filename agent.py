editation")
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
