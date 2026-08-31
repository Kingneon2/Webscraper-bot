import os
import asyncio
from flask import Flask, request, jsonify
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from playwright.async_api import async_playwright

# --- Playwright path for Render ---
PLAYWRIGHT_BROWSERS_PATH = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "/opt/render/project/.cache/playwright")
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = PLAYWRIGHT_BROWSERS_PATH

# --- Flask app ---
app = Flask(__name__)
PORT = int(os.environ.get("PORT", 8000))

# --- Telegram setup ---
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not TELEGRAM_TOKEN:
    raise ValueError("TELEGRAM_BOT_TOKEN not set")

bot_app = Application.builder().token(TELEGRAM_TOKEN).build()

# --- Routes ---
@app.route('/')
def health():
    return "Bot is running!", 200

@app.route('/webhook', methods=['POST'])
async def webhook():
    data = request.get_json(force=True)
    update = Update.de_json(data, bot_app.bot)
    await bot_app.process_update(update)
    return "OK", 200

# --- Handlers ---
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 Web Scraper Bot\n\n"
        "Send /scrape https://example.com"
    )

async def scrape(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args:
        await update.message.reply_text("Usage: /scrape https://example.com")
        return

    url = context.args[0]
    if not url.startswith("http://") and not url.startswith("https://"):
        url = "https://" + url

    await update.message.reply_text(f"🔍 Scraping {url}... (up to 60s)")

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

# --- Register handlers ---
bot_app.add_handler(CommandHandler("start", start))
bot_app.add_handler(CommandHandler("scrape", scrape))

# --- Main ---
def main():
    webhook_url = f"https://{os.environ['RENDER_EXTERNAL_HOSTNAME']}/webhook"

    async def set_webhook():
        await bot_app.bot.delete_webhook(drop_pending_updates=True)
        await bot_app.bot.set_webhook(url=webhook_url)
        print(f"Webhook set to: {webhook_url}")

    asyncio.run(set_webhook())
    app.run(host='0.0.0.0', port=PORT, debug=False, use_reloader=False)

if __name__ == "__main__":
    main()
