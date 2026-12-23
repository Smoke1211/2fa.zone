import os
import time
import asyncio
import threading
import logging
import discord
from discord.ext import commands
import pyotp
from flask import Flask, jsonify

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("2fa-bot")

TOKEN = os.getenv("DISCORD_TOKEN", "")
LOG_CHANNEL_ID = int(os.getenv("LOG_CHANNEL_ID", "0") or 0)

web = Flask(__name__)

@web.route("/")
@web.route("/health")
def health():
    return jsonify({"ok": True, "bot": bot.user.name if bot and bot.user else "starting"})

def run_web():
    port = int(os.getenv("PORT", "7860"))
    web.run(host="0.0.0.0", port=port, threaded=True)

intents = discord.Intents.default()
intents.message_content = True
intents.dm_messages = True
bot = commands.Bot(command_prefix="!", intents=intents, help_command=None)

def normalize_secret(s: str) -> str:
    s = s.strip().replace(" ", "").replace("-", "")
    if s.lower().startswith("otpauth://"):
        from urllib.parse import urlparse, parse_qs
        q = parse_qs(urlparse(s).query)
        return (q.get("secret") or [""])[0].strip().upper()
    return s.upper()

def is_valid_base32(s: str) -> bool:
    try:
        pyotp.totp.TOTP(s).now()
        return True
    except Exception:
        return False

def code_and_remaining(secret: str):
    totp = pyotp.TOTP(secret)
    now = int(time.time())
    remaining = 30 - (now % 30)
    return totp.now(), remaining

@bot.event
async def on_ready():
    log.info("Bot online como %s", bot.user)

@bot.command(name="2fa")
async def cmd_2fa(ctx, *, raw: str = ""):
    try:
        await ctx.message.delete()
    except Exception:
        pass

    secret = normalize_secret(raw)
    if not secret:
        return await ctx.author.send("Uso: `!2fa <chave-base32>`")

    if not is_valid_base32(secret):
        return await ctx.author.send("❌ Chave inválida. Precisa ser base32 (A-Z, 2-7).")

    code, rem = code_and_remaining(secret)
    embed = discord.Embed(title="🔐 Código 2FA", color=0x5865f2)
    embed.add_field(name="Código", value=f"`{code[:3]} {code[3:]}`", inline=False)
    embed.add_field(name="Expira em", value=f"**{rem}s**", inline=True)
    embed.set_footer(text="Expira em 30s · não compartilhe")

    try:
        await ctx.author.send(embed=embed)
        await ctx.send("✅ Código enviado no seu DM.", delete_after=5)
    except discord.Forbidden:
        await ctx.send(f"⚠️ DM fechado. Código (expira em {rem}s): `{code}`", delete_after=25)

    if LOG_CHANNEL_ID:
        ch = bot.get_channel(LOG_CHANNEL_ID)
        if ch:
            await ch.send(f"`{ctx.author}` gerou um código 2FA às <t:{int(time.time())}:T>")

@bot.command(name="2fa_auto")
async def cmd_2fa_auto(ctx, *, raw: str = ""):
    try:
        await ctx.message.delete()
    except Exception:
        pass

    secret = normalize_secret(raw)
    if not secret or not is_valid_base32(secret):
        return await ctx.author.send("❌ Chave inválida ou vazia.")

    msg = await ctx.author.send("🔄 Gerando códigos por 5 minutos…")
    end = time.time() + 300
    while time.time() < end:
        code, rem = code_and_remaining(secret)
        embed = discord.Embed(title="🔐 2FA (auto)", description=f"`{code[:3]} {code[3:]}`", color=0x5865f2)
        embed.set_footer(text=f"Expira em {rem}s")
        await msg.edit(content=None, embed=embed)
        await asyncio.sleep(rem + 1)

@bot.command(name="help2fa")
async def cmd_help(ctx):
    help_embed = discord.Embed(title="Como usar", color=0x5865f2)
    help_embed.description = (
        "`!2fa <chave>` — gera o código uma vez (envia no DM e apaga sua mensagem).\n"
        "`!2fa_auto <chave>` — atualiza o código a cada 30s por 5 minutos.\n\n"
        "Aceita chave base32 (`JBSWY3DPEHPK3PXP`) ou a URI `otpauth://totp/...` inteira."
    )
    await ctx.send(embed=help_embed, delete_after=30)

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    if not TOKEN:
        log.error("DISCORD_TOKEN não definido")
    else:
        bot.run(TOKEN)
