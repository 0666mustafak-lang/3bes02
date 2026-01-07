import asyncio
import os
import random
import string
import re
from telethon import TelegramClient, events, Button
from telethon.errors import SessionPasswordNeededError

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
BOT_TOKEN = os.environ["BOT_TOKEN"]

bot = TelegramClient("bot", API_ID, API_HASH).start(bot_token=BOT_TOKEN)
state = {}

def rnd_name():
    return ''.join(random.choices(string.ascii_letters + string.digits, k=10)) + ".mp4"

def clean_caption(txt):
    return re.sub(r'@\w+|https?://\S+', '', txt or '')

# ================= START =================
@bot.on(events.NewMessage(pattern="/start"))
async def start(event):
    uid = event.sender_id
    state[uid] = {
        "step": "phone",
        "phone": None,
        "phone_code_hash": None,
        "tmp": None,
        "client": None,
        "mode": None,
        "send_mode": None,
        "transfer_mode": "normal",
        "order": "start",
        "limit": None,
        "link": None,
        "delay": 0,
        "batch": 0,
        "running": False,
        "sent": 0,
        "total": 0,
        "status": None
    }
    await event.respond("📱 أرسل رقم الهاتف مع المفتاح الدولي")

# ================= FLOW =================
@bot.on(events.NewMessage)
async def flow(event):
    uid = event.sender_id
    if uid not in state:
        return
    s = state[uid]
    txt = (event.text or "").strip()

    if s["step"] == "phone":
        s["phone"] = txt
        c = TelegramClient(f"s_{uid}", API_ID, API_HASH)
        await c.connect()
        sent = await c.send_code_request(txt)
        s["phone_code_hash"] = sent.phone_code_hash
        s["tmp"] = c
        s["step"] = "code"
        await event.respond("🔑 أرسل كود التحقق")
        return

    if s["step"] == "code":
        try:
            await s["tmp"].sign_in(
                phone=s["phone"],
                code=txt,
                phone_code_hash=s["phone_code_hash"]
            )
        except SessionPasswordNeededError:
            s["step"] = "2fa"
            await event.respond("🔐 أرسل رمز 2FA")
            return
        s["client"] = s["tmp"]
        s["step"] = "mode"
        await choose_mode(event)
        return

    if s["step"] == "2fa":
        await s["tmp"].sign_in(password=txt)
        s["client"] = s["tmp"]
        s["step"] = "mode"
        await choose_mode(event)
        return

    if s["step"] == "limit":
        s["limit"] = int(txt)
        s["step"] = "link"
        await event.respond("🔗 أرسل الرابط")
        return

    if s["step"] == "link":
        s["link"] = txt
        s["running"] = True
        s["sent"] = 0
        s["status"] = await event.respond(
            "🚀 بدء العملية...",
            buttons=[[Button.inline("⏸️ إيقاف", b"stop")]]
        )
        asyncio.create_task(run(s))
        return

# ================= MENUS =================
async def choose_mode(event):
    await event.respond(
        "اختر العملية:",
        buttons=[
            [Button.inline("📤 نقل للكروبات أو القنوات", b"transfer")],
            [Button.inline("🕵️‍♂️ سرقة للرسائل المحفوظة", b"steal")]
        ]
    )

async def choose_steal_mode(event):
    await event.respond(
        "اختر طريقة السرقة:",
        buttons=[
            [Button.inline("⚡ إرسال دفعة", b"fast")],
            [Button.inline("📦 تجميع كل المقاطع ثم إرسال", b"all")],
            [Button.inline("🔓 سرقة من قناة محمية", b"protected")]
        ]
    )

# ================= CALLBACK =================
@bot.on(events.CallbackQuery)
async def cb(event):
    await event.answer()
    uid = event.sender_id
    s = state.get(uid)
    if not s:
        return

    if event.data == b"stop":
        s["running"] = False
        await event.respond("⏹️ تم إيقاف العملية")
        return

    if event.data == b"transfer":
        s["mode"] = "transfer"
        await event.respond(
            "اختر طريقة النقل:",
            buttons=[
                [Button.inline("📦 تجميع كل المقاطع ثم إرسال", b"transfer_all")],
                [Button.inline("🔢 تحديد عدد المقاطع", b"limit")],
                [Button.inline("⬆️ من البداية → للنهاية", b"order_start")],
                [Button.inline("⬇️ من النهاية → للبداية", b"order_end")]
            ]
        )
        return

    if event.data == b"transfer_all":
        s["transfer_mode"] = "all"
        s["step"] = "link"
        await event.respond("📦 نقل تجميعي لحظي\n🔗 أرسل الرابط")
        return

    if event.data == b"order_start":
        s["order"] = "start"
        return

    if event.data == b"order_end":
        s["order"] = "end"
        return

    if event.data == b"steal":
        s["mode"] = "steal"
        await choose_steal_mode(event)
        return

    if event.data == b"fast":
        s["send_mode"] = "fast"
        s["step"] = "link"
        await event.respond("⚡ إرسال دفعة\n🔗 أرسل الرابط")
        return

    if event.data == b"all":
        s["send_mode"] = "all"
        s["step"] = "link"
        await event.respond("📦 تجميع كل المقاطع ثم إرسال\n🔗 أرسل الرابط")
        return

    if event.data == b"protected":
        s["send_mode"] = "protected"
        s["step"] = "link"
        await event.respond("🔓 سرقة من قناة محمية\n🔗 أرسل الرابط")
        return

# ================= RUN =================
async def run(s):
    c = s["client"]

    # ===== السرقة =====
    if s["mode"] == "steal":
        src = await c.get_entity(s["link"])
        dst = await c.get_entity("me")

        videos = []
        async for m in c.iter_messages(src, limit=s["limit"]):
            if not s["running"]:
                return
            if m.video:
                videos.append(m)

        s["total"] = len(videos)

        batch = []
        for i, m in enumerate(videos, start=1):
            if not s["running"]:
                break

            if s["send_mode"] == "protected":
                path = await c.download_media(m.video)
                batch.append(path)
            else:
                batch.append(m.video)

            if len(batch) == 10 or i == len(videos):
                await c.send_file(dst, batch)
                if s["send_mode"] == "protected":
                    for f in batch:
                        os.remove(f)
                s["sent"] += len(batch)
                batch.clear()
                await s["status"].edit(
                    f"📊 التقدم\n🎞️ {s['sent']} / {s['total']}",
                    buttons=[[Button.inline("⏸️ إيقاف", b"stop")]]
                )

    # ===== النقل =====
    else:
        src = await c.get_entity("me")
        dst = await c.get_entity(s["link"])

        msgs = []
        async for m in c.iter_messages(src, limit=s["limit"]):
            if m.video:
                msgs.append(m)

        if s["order"] == "end":
            msgs.reverse()

        if s["transfer_mode"] == "all":
            s["total"] = len(msgs)
            for i in range(0, len(msgs), 10):
                if not s["running"]:
                    break
                chunk = msgs[i:i+10]
                await c.send_file(dst, [m.video for m in chunk])
                s["sent"] += len(chunk)
                await s["status"].edit(
                    f"📊 التقدم\n🎞️ {s['sent']} / {s['total']}",
                    buttons=[[Button.inline("⏸️ إيقاف", b"stop")]]
                )
        else:
            s["total"] = len(msgs)
            for m in msgs:
                if not s["running"]:
                    break
                await c.send_file(dst, m.video, caption=clean_caption(m.text))
                s["sent"] += 1
                await s["status"].edit(
                    f"📊 التقدم\n🎞️ {s['sent']} / {s['total']}",
                    buttons=[[Button.inline("⏸️ إيقاف", b"stop")]]
                )

bot.run_until_disconnected()
