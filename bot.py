import os
import asyncio
import threading
from flask import Flask, request, jsonify
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from playwright.async_api import async_playwright

# --- Playwright path for Render ---
PLAYWRIGHT_BROWSERS_PATH = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "/opt/render/project/.cache/playwright")
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = PLAYWRIGHT_BROWSERS_PATH

# --- Flask app ---
app = Flask(__name__)
PORT = int(os.environ.get("PORT", 10000))  # Render's default port

@app.route('/')
def health():
    return "Bot is running!", 200

@app.route('/webhook', methods=['POST'])
async def webhook():
    """Handle incoming Telegram updates via webhook."""
    try:
        data = request.get_json(force=True)
        update = Update.de_json(data, bot_app.bot)
        await bot_app.process_update(update)
        return "OK", 200
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# --- Telegram setup ---
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not TELEGRAM_TOKEN:
    raise ValueError("TELEGRAM_BOT_TOKEN not set")

# --- Create bot application ---
bot_app = Application.builder().token(TELEGRAM_TOKEN).build()
bot_app.add_handler(CommandHandler("start", start))
bot_app.add_handler(CommandHandler("scrape", scrape))

# --- Bot Handlers ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 **Web Scraper Bot**\n\n"
        "Send /scrape followed by a URL\n"
        "Example: `/scrape https://example.com`\n\n"
        "I'll return:\n"
        "• Page title\n"
        "• Meta description\n"
        "• First 5 links\n"
        "• First 3 images\n\n"
        "⚠️ Large or slow sites may take up to 60 seconds."
    )

async def scrape(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /scrape https://example.com")
        return

    url = context.args[0]
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url

    await update.message.reply_text(f"🔍 Scraping {url}... (this may take up to 60 seconds)")

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(
                headless=True,
                args=['--no-sandbox', '--disable-setuid-sandbox']
            )
            page = await browser.new_page()
            await page.goto(url, timeout=60000, wait_until='domcontentloaded')

            title = await page.title()

            desc_el = await page.query_selector('meta[name="description"]')
            description = "No description"
            if desc_el:
                description = await desc_el.get_attribute('content') or "No description"

            links = await page.eval_on_selector_all(
                'a[href]',
                'els => els.slice(0,5).map(el => el.href)'
            )

            images = await page.eval_on_selector_all(
                'img[src]',
                'els => els.slice(0,3).map(el => el.src)'
            )

            await browser.close()

            response = f"📄 **Title:** {title}\n"
            response += f"📝 **Description:** {description[:200]}\n\n"
            response += f"🔗 **Links:**\n" + "\n".join(links[:5]) + "\n\n"
            response += f"🖼️ **Images:**\n" + "\n".join(images[:3])

            if len(response) > 4000:
                response = response[:4000] + "... (truncated)"

            await update.message.reply_text(response)

    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)[:200]}")

# --- Main Function ---
def main():
    # Set webhook
    hostname = os.environ.get('RENDER_EXTERNAL_HOSTNAME')
    if not hostname:
        hostname = 'webscraper-bot-eo90.onrender.com'  # fallback
    webhook_url = f"https://{hostname}/webhook"

    async def setup_bot():
        await bot_app.initialize()
        await bot_app.start()
        await bot_app.bot.delete_webhook(drop_pending_updates=True)
        await bot_app.bot.set_webhook(url=webhook_url)
        print(f"✅ Webhook set to: {webhook_url}")

    asyncio.run(setup_bot())

    # Start Flask server in a separate thread
    def run_flask():
        app.run(host='0.0.0.0', port=PORT, debug=False, use_reloader=False)

    flask_thread = threading.Thread(target=run_flask)
    flask_thread.start()

    print(f"🚀 Flask server running on port {PORT}")

    # Keep the main thread alive
    flask_thread.join()

if __name__ == "__main__":
    main()
