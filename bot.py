import asyncio
import base64
from datetime import datetime
import html
import logging
import os
import re
import threading
import time

# ==========================================
# 🛡️ EVENT LOOP + PYROGRAM + PY-TGCALLS COMPATIBILITY PATCH
# ==========================================
try:
  asyncio.get_event_loop()
except RuntimeError:
  _boot_loop = asyncio.new_event_loop()
  asyncio.set_event_loop(_boot_loop)

import pyrogram
import pyrogram.errors as _pyro_errors

if not hasattr(pyrogram, "crypto_executor"):
  pyrogram.crypto_executor = object()

_fallback_err = getattr(_pyro_errors, "RPCError", Exception)
for _err_name in (
    "GroupcallForbidden",
    "GroupcallInvalid",
    "GroupcallAnonymousForbidden",
    "GroupcallNotModified",
    "GroupcallAlreadyStarted",
    "GroupcallAlreadyEnded",
    "ParticipantsForbidden",
    "ChatAdminRequired",
    "UserNotParticipant",
):
  if not hasattr(_pyro_errors, _err_name):
    setattr(_pyro_errors, _err_name, _fallback_err)

from aiogram import Bot, Dispatcher, F, types
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    ChatPermissions,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
import aiosqlite
from flask import Flask
import yt_dlp

# ==========================================
# ⚙️ SHADOW PREMIUM CONFIGURATION
# ==========================================
BOT_TOKEN = os.environ.get(
    "BOT_TOKEN", "9006198256:AAGEKPxHpesX3Q23CdJ-wToap3bqUYcHiSk"
).strip()
if not BOT_TOKEN:
  raise RuntimeError("BOT_TOKEN is missing")

OWNER_ID = int(os.environ.get("OWNER_ID", "8798123736"))
DB_PATH = "bot_data.db"
MEDIA_CACHE_DIR = "vc_media_cache"
BRAND_NAME = "𝐒𝐇𝐀𝐃𝐎𝐖 𝕏 BOt"
OWNER_CONTACT_URL = "https://t.me/Auto_2026_2"

API_ID = int(os.environ.get("API_ID", "21169718"))
API_HASH = os.environ.get(
    "API_HASH", "ecd5f5f839b83c4262d2a9b4bbbca095"
).strip()
VC_SESSION_STRING = os.environ.get("VC_SESSION_STRING", "").strip()
if not VC_SESSION_STRING and os.path.exists("vc_session.txt"):
  VC_SESSION_STRING = "".join(
      ch
      for ch in open("vc_session.txt", encoding="ascii").read()
      if ch.isascii() and not ch.isspace()
  )
YT_PROXY = os.environ.get("YT_PROXY", "").strip()
YT_COOKIES_B64 = os.environ.get("YT_COOKIES_B64", "").strip()
YT_COOKIES_PATH = os.environ.get("YT_COOKIES_PATH", "").strip()


def _resolve_cookies_file() -> str:
  if YT_COOKIES_PATH and os.path.exists(YT_COOKIES_PATH):
    return YT_COOKIES_PATH
  if os.path.exists("cookies.txt"):
    return "cookies.txt"
  if YT_COOKIES_B64:
    out_path = "yt_runtime_cookies.txt"
    try:
      raw = base64.b64decode("".join(YT_COOKIES_B64.split()))
      with open(out_path, "wb") as f:
        f.write(raw)
      return out_path
    except Exception:
      pass
  return ""


YT_COOKIES_FILE = _resolve_cookies_file()

os.makedirs(MEDIA_CACHE_DIR, exist_ok=True)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

vc_app = None
vc_calls = None
VC_READY = False
VC_LAST_ERROR = ""
_vc_lock = asyncio.Lock()

chat_queues: dict[int, list[dict]] = {}
active_playback: dict[int, dict] = {}
last_media_by_chat: dict[int, dict] = {}
prefetched_tracks: dict[tuple[int, str], dict] = {}
_auto_next_tasks: dict[int, asyncio.Task] = {}
_progress_tasks: dict[int, asyncio.Task] = {}

user_spam_tracker = {}
bad_words_18 = [
    "18+",
    "sex",
    "porn",
    "xxx",
    "nude",
    "hentai",
    "nsfw",
    "ဖာ",
    "လိုး",
    "စောက်",
    "အဖုတ်",
    "လီး",
    "ကာမ",
    "အပြာ",
]

burmese_auto_replies = {
    "မင်္ဂလာပါ": "မင်္ဂလာပါခင်ဗျာ ✨ ဘာများ ကူညီပေးရမလဲခင်ဗျာ။",
    "ဟယ်လို": "မင်္ဂလာပါခင်ဗျာ 😊 ပြောစရာရှိရင် ပြောလို့ရပါတယ်ခင်ဗျာ။",
    "hi": "မင်္ဂလာပါခင်ဗျာ ✨ ဘာများ ကူညီပေးရမလဲခင်ဗျာ။",
    "hello": "မင်္ဂလာပါခင်ဗျာ 😊 ပြောစရာရှိရင် ပြောလို့ရပါတယ်ခင်ဗျာ။",
    "ကျေးဇူးတင်ပါတယ်": "ရပါတယ်ခင်ဗျာ ❤️ ထပ်လိုအပ်တာရှိရင်လည်း ပြောပါခင်ဗျာ။",
    "ကျေးဇူးပဲ": "ရပါတယ်ခင်ဗျာ ❤️ ဆက်လက်အားပေးပါဦးခင်ဗျာ။",
    "thanks": "ရပါတယ်ခင်ဗျာ ❤️ ထပ်လိုအပ်တာရှိရင်လည်း ပြောပါခင်ဗျာ။",
    "thank you": "ရပါတယ်ခင်ဗျာ ❤️ ထပ်လိုအပ်တာရှိရင်လည်း ပြောပါခင်ဗျာ။",
    "ဘယ်လိုလဲ": "အဆင်ပြေပါတယ်ခင်ဗျာ ✨ ခင်ဗျားရော နေကောင်းရဲ့လား။",
    "နေကောင်းလား": "ဟုတ်ကဲ့ ကောင်းပါတယ်ခင်ဗျာ 😊 ခင်ဗျားလည်း ကျန်းမာပျော်ရွှင်ပါစေခင်ဗျာ။",
    "ဟုတ်ကဲ့": "ဟုတ်ကဲ့ပါခင်ဗျာ ✦ ဆက်လက်ဆောင်ရွက်နိုင်ပါတယ်။",
    "ဘာလုပ်နေလဲ": (
        "VC မှာ သီချင်းဖွင့်ပေးရင်း Group ကိုလည်း စောင့်ကြပ်ပေးနေပါတယ်ခင်ဗျာ 😊"
    ),
}


class BroadcastState(StatesGroup):
  waiting_for_content = State()


class WelcomeSetupState(StatesGroup):
  waiting_for_welcome = State()


# ==========================================
# 🌐 KEEP-ALIVE SERVER
# ==========================================
app = Flask(__name__)


@app.route("/")
def home():
  return f"{BRAND_NAME} ONLINE"


def run_flask():
  port = int(os.environ.get("PORT", 8080))
  app.run(host="0.0.0.0", port=port)


# ==========================================
# 🗄️ DATABASE (SQLITE)
# ==========================================
async def init_db():
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS group_members (
                chat_id INTEGER,
                user_id INTEGER,
                full_name TEXT,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS groups (
                chat_id INTEGER PRIMARY KEY,
                title TEXT,
                invite_link TEXT,
                welcome_msg TEXT DEFAULT '◈ <b>{NAME}</b> ကို <b>{GROUPNAME}</b> မှ လှိုက်လှဲစွာ ကြိုဆိုပါသည်။\n◈ Group စည်းကမ်းများကို လိုက်နာပေးပါခင်ဗျာ။',
                leave_msg TEXT DEFAULT '◈ <b>{NAME}</b> သည် Group ထဲမှ ထွက်ခွာသွားပါပြီ။',
                rules_text TEXT DEFAULT '◈ ခွင့်ပြုချက်မရှိဘဲ Link ချခြင်း မပြုရ။\n◈ Spam စာများ အဆက်မပြတ် မပို့ရ။\n◈ 18+ ပုံ၊ စာ၊ Sticker များ တင်ခြင်း မပြုရ။',
                channel_url TEXT DEFAULT 'https://t.me/Auto_2026_2',
                welcome_photo TEXT DEFAULT '',
                is_premium INTEGER DEFAULT 0,
                captcha_enabled INTEGER DEFAULT 0,
                anti_forward INTEGER DEFAULT 0,
                night_mode INTEGER DEFAULT 0
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS warns (
                chat_id INTEGER,
                user_id INTEGER,
                warn_count INTEGER DEFAULT 0,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS filters (
                chat_id INTEGER,
                keyword TEXT,
                reply_text TEXT,
                PRIMARY KEY (chat_id, keyword)
            )
        """)
    await db.execute("""
            CREATE TABLE IF NOT EXISTS spam_words (
                chat_id INTEGER,
                phrase TEXT,
                PRIMARY KEY (chat_id, phrase)
            )
        """)
    await db.commit()


async def add_user(user: types.User, chat_id: int | None = None):
  if not user or user.is_bot:
    return
  clean_name = (user.full_name or "User").replace("<", "").replace(">", "")
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "INSERT OR REPLACE INTO users (user_id, username, full_name) VALUES (?,"
        " ?, ?)",
        (user.id, user.username, clean_name),
    )
    if chat_id is not None:
      await db.execute(
          "INSERT OR REPLACE INTO group_members (chat_id, user_id, full_name)"
          " VALUES (?, ?, ?)",
          (chat_id, user.id, clean_name),
      )
    await db.commit()


async def save_group(chat: types.Chat, link: str = "Invite Link မရရှိသေးပါ"):
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        """
            INSERT INTO groups (chat_id, title, invite_link)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id) DO UPDATE SET
                title = excluded.title,
                invite_link = CASE
                    WHEN excluded.invite_link != 'Invite Link မရရှိသေးပါ' THEN excluded.invite_link
                    ELSE groups.invite_link
                END
        """,
        (chat.id, chat.title, link),
    )
    await db.commit()


async def get_group(chat_id: int):
  async with aiosqlite.connect(DB_PATH) as db:
    db.row_factory = aiosqlite.Row
    async with db.execute(
        "SELECT * FROM groups WHERE chat_id = ?", (chat_id,)
    ) as cur:
      row = await cur.fetchone()
      return dict(row) if row else None


async def is_admin(chat_id: int, user_id: int) -> bool:
  if user_id == OWNER_ID:
    return True
  try:
    m = await bot.get_chat_member(chat_id, user_id)
    return m.status in ["administrator", "creator"]
  except Exception:
    return False


def format_welcome_template(
    template: str, member: types.User, chat: types.Chat, rules_text: str
) -> str:
  now_dt = datetime.now()
  first_name = member.first_name or "User"
  last_name = member.last_name or ""
  full_name = member.full_name or first_name
  username_str = (
      f"@{member.username}" if member.username else html.escape(first_name)
  )
  mention_html = (
      f"<a href='tg://user?id={member.id}'>{html.escape(first_name)}</a>"
  )

  replacements = {
      "{ID}": str(member.id),
      "{id}": str(member.id),
      "{NAME}": html.escape(first_name),
      "{name}": html.escape(first_name),
      "{SURNAME}": html.escape(last_name),
      "{surname}": html.escape(last_name),
      "{NAMESURNAME}": html.escape(full_name),
      "{namesurname}": html.escape(full_name),
      "{LANG}": html.escape(member.language_code or "en"),
      "{lang}": html.escape(member.language_code or "en"),
      "{DATE}": now_dt.strftime("%Y-%m-%d"),
      "{date}": now_dt.strftime("%Y-%m-%d"),
      "{TIME}": now_dt.strftime("%H:%M"),
      "{time}": now_dt.strftime("%H:%M"),
      "{WEEKDAY}": now_dt.strftime("%A"),
      "{weekday}": now_dt.strftime("%A"),
      "{MENTION}": mention_html,
      "{mention}": mention_html,
      "{USERNAME}": html.escape(username_str),
      "{username}": html.escape(username_str),
      "{GROUPNAME}": html.escape(chat.title or "Group"),
      "{groupname}": html.escape(chat.title or "Group"),
      "{RULES}": rules_text or "စည်းကမ်း မသတ်မှတ်ရသေးပါ။",
      "{rules}": rules_text or "စည်းကမ်း မသတ်မှတ်ရသေးပါ။",
  }

  result = template
  for key, val in replacements.items():
    result = result.replace(key, val)
  return result


async def safe_edit_message(
    call: types.CallbackQuery,
    text: str,
    reply_markup=None,
    disable_web_page_preview: bool = False,
):
  try:
    await call.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=reply_markup,
        disable_web_page_preview=disable_web_page_preview,
    )
  except TelegramBadRequest as e:
    if "message is not modified" not in str(e).lower():
      raise
  await call.answer()


# ==========================================
# ⚡ TURBO VC STREAM, TELEGRAM MEDIA REPLY, MUTE/UNMUTE & TIMER
# ==========================================
def _fmt_mmss(sec: int) -> str:
  sec = max(0, int(sec))
  m, s = divmod(sec, 60)
  return f"{m:02d}:{s:02d}"


def _build_progress_bar(elapsed: int, total: int, length: int = 11) -> str:
  if total <= 0:
    return f"{_fmt_mmss(elapsed)} | ●{'─' * (length - 1)} | -00:00"
  ratio = min(1.0, max(0.0, elapsed / total))
  pos = min(length - 1, int(ratio * (length - 1)))
  bar = ("─" * pos) + "●" + ("─" * (length - 1 - pos))
  rem = max(0, total - elapsed)
  return f"{_fmt_mmss(elapsed)} | {bar} | -{_fmt_mmss(rem)}"


def player_control_keyboard(chat_id: int, is_muted: bool = False):
  talk_btn = (
      InlineKeyboardButton(
          text="🔊 ဆက်ဖွင့်မယ်", callback_data=f"vc_unmute_{chat_id}"
      )
      if is_muted
      else InlineKeyboardButton(
          text="🎙️ စကားပြောမယ်", callback_data=f"vc_mute_{chat_id}"
      )
  )
  return InlineKeyboardMarkup(
      inline_keyboard=[[
          talk_btn,
          InlineKeyboardButton(
              text="⏭️ Skip", callback_data=f"vc_skip_{chat_id}"
          ),
          InlineKeyboardButton(
              text="⏹️ Stop", callback_data=f"vc_stop_{chat_id}"
          ),
      ]]
  )


def format_vc_player_card(
    title: str,
    duration: int,
    requester_name: str,
    elapsed: int = 0,
    mode_label: str = "VC ကနေ ဖွင့်နေပါပြီ",
    queue_left: int = 0,
    media_kind: str = "သီချင်း",
) -> str:
  dur_str = f"{duration // 60}:{duration % 60:02d} min" if duration > 0 else "N/A"
  prog = _build_progress_bar(elapsed, duration)
  q_line = (
      f"\n◈ <b>Queue ထဲ ကျန်ရှိပုဒ်:</b> <code>{queue_left}</code>"
      if queue_left > 0
      else ""
  )
  return (
      f"🎵 <b>{html.escape(mode_label)} ({html.escape(media_kind)})</b>\n"
      f"━━━━━━━━━━━━━━━━━━━━\n"
      f"◈ <b>Title:</b> {html.escape(title)}\n"
      f"◈ <b>Duration:</b> <code>{dur_str}</code>\n"
      f"◈ <b>Requested by:</b> {html.escape(requester_name)}"
      f"{q_line}\n"
      f"━━━━━━━━━━━━━━━━━━━━\n"
      f"<code>{prog}</code>"
  )


def format_queue_added_card(
    pos: int, title: str, watch_url: str, duration: int, requester_name: str
) -> str:
  mins, secs = divmod(max(0, int(duration)), 60)
  dur_str = f"{mins}:{secs:02d} 𝖬𝗂𝗇𝗎𝗍𝖾𝗌" if duration > 0 else "N/A"
  link_part = f" (<code>{html.escape(watch_url)}</code>)" if watch_url else ""
  return (
      f"➲ 𝖠𝖽𝖽𝖾𝖽 𝖳𝗈 𝖰𝗎𝖾𝗎𝖾 𝖠𝗍 #{pos}\n\n"
      f"- 𝖳𝗂𝗍𝗅𝖾 : {html.escape(title)}{link_part}\n"
      f"- 𝖣𝗎𝗋𝖺𝗍𝗂𝗈𝗇 : {dur_str}\n"
      f"- 𝖱𝖾𝗊𝗎𝖾𝗌𝗍𝖾𝖽 𝖡𝗒 : {html.escape(requester_name)}"
  )


def _extract_reply_media_meta(reply_msg: types.Message | None) -> dict | None:
  if not reply_msg:
    return None
  if reply_msg.audio:
    aud = reply_msg.audio
    title = aud.title or aud.file_name or "Telegram Audio"
    return {
        "chat_id": reply_msg.chat.id,
        "message_id": reply_msg.message_id,
        "title": title,
        "duration": int(aud.duration or 0),
        "is_video": False,
        "ext": os.path.splitext(aud.file_name or "")[1] or ".mp3",
    }
  if reply_msg.voice:
    vc = reply_msg.voice
    return {
        "chat_id": reply_msg.chat.id,
        "message_id": reply_msg.message_id,
        "title": "Voice Message",
        "duration": int(vc.duration or 0),
        "is_video": False,
        "ext": ".ogg",
    }
  if reply_msg.video:
    vid = reply_msg.video
    title = vid.file_name or "Telegram Video"
    return {
        "chat_id": reply_msg.chat.id,
        "message_id": reply_msg.message_id,
        "title": title,
        "duration": int(vid.duration or 0),
        "is_video": True,
        "ext": os.path.splitext(vid.file_name or "")[1] or ".mp4",
    }
  if reply_msg.video_note:
    vn = reply_msg.video_note
    return {
        "chat_id": reply_msg.chat.id,
        "message_id": reply_msg.message_id,
        "title": "Video Note",
        "duration": int(vn.duration or 0),
        "is_video": True,
        "ext": ".mp4",
    }
  if reply_msg.document and reply_msg.document.mime_type:
    mime = reply_msg.document.mime_type.lower()
    fname = reply_msg.document.file_name or "Media File"
    ext = os.path.splitext(fname)[1].lower()
    if (
        mime.startswith("audio/")
        or mime.startswith("video/")
        or ext in {".mp3", ".mp4", ".m4a", ".ogg", ".wav", ".mkv", ".webm"}
    ):
      return {
          "chat_id": reply_msg.chat.id,
          "message_id": reply_msg.message_id,
          "title": fname,
          "duration": 0,
          "is_video": mime.startswith("video/")
          or ext in {".mp4", ".mkv", ".webm"},
          "ext": ext or ".mp3",
      }
  return None


async def _download_telegram_reply_media(meta: dict) -> str:
  if vc_app is None:
    raise RuntimeError("VC userbot client not ready")
  target_path = os.path.join(
      MEDIA_CACHE_DIR, f"{meta['chat_id']}_{meta['message_id']}{meta['ext']}"
  )
  if os.path.exists(target_path) and os.path.getsize(target_path) > 0:
    return target_path

  pyro_msg = await asyncio.wait_for(
      vc_app.get_messages(meta["chat_id"], meta["message_id"]), timeout=10.0
  )
  if not pyro_msg or pyro_msg.empty:
    raise RuntimeError("Telegram media message ကို ဖတ်မရပါ။")

  dl_path = await asyncio.wait_for(
      pyro_msg.download(file_name=target_path), timeout=45.0
  )
  if not dl_path or not os.path.exists(dl_path):
    raise RuntimeError("Telegram media download မအောင်မြင်ပါ။")
  return dl_path


def _cleanup_cached_files():
  try:
    for fname in os.listdir(MEDIA_CACHE_DIR):
      fpath = os.path.join(MEDIA_CACHE_DIR, fname)
      if os.path.isfile(fpath):
        os.remove(fpath)
  except Exception:
    pass


async def ensure_vc_ready() -> bool:
  global vc_app, vc_calls, VC_READY, VC_LAST_ERROR
  if (
      VC_READY
      and vc_calls is not None
      and vc_app is not None
      and vc_app.is_connected
  ):
    return True
  if not (API_ID and API_HASH and VC_SESSION_STRING):
    VC_LAST_ERROR = "API_ID / API_HASH / VC_SESSION_STRING missing"
    return False

  clean_session = "".join(VC_SESSION_STRING.split())
  if len(clean_session) < 300:
    VC_LAST_ERROR = (
        "Invalid or truncated Pyrogram VC_SESSION_STRING"
        f" (len={len(clean_session)})"
    )
    return False

  async with _vc_lock:
    if (
        VC_READY
        and vc_calls is not None
        and vc_app is not None
        and vc_app.is_connected
    ):
      return True
    app_client = None
    try:
      if not hasattr(pyrogram, "crypto_executor"):
        pyrogram.crypto_executor = object()

      from pyrogram import Client
      from pytgcalls import PyTgCalls

      app_client = Client(
          name="shadow_vc_userbot",
          api_id=API_ID,
          api_hash=API_HASH,
          session_string=clean_session,
          in_memory=True,
          no_updates=True,
      )
      await app_client.start()
      me = await app_client.get_me()

      calls_client = PyTgCalls(app_client)
      await calls_client.start()

      vc_app = app_client
      vc_calls = calls_client
      VC_READY = True
      VC_LAST_ERROR = ""
      logging.info(f"VC Userbot ready: {me.first_name} ({me.id})")
      return True
    except Exception as e:
      VC_READY = False
      VC_LAST_ERROR = repr(e)
      logging.error(f"VC ready error: {e!r}")
      try:
        if app_client is not None and app_client.is_connected:
          await app_client.stop()
      except Exception:
        pass
      vc_app = None
      vc_calls = None
      return False


async def _ensure_vc_in_group(chat_id: int):
  if vc_app is None:
    return
  try:
    await vc_app.get_chat(chat_id)
    return
  except Exception:
    pass
  try:
    link = await bot.export_chat_invite_link(chat_id)
    if link:
      await vc_app.join_chat(link)
  except Exception as e:
    logging.warning(f"Could not auto-join userbot to {chat_id}: {e}")


async def _join_and_play_vc(
    chat_id: int, stream_url: str, is_video: bool = True, start_seconds: int = 0
):
  if vc_calls is None or vc_app is None:
    raise RuntimeError(f"VC client not initialized: {VC_LAST_ERROR}")
  try:
    await asyncio.wait_for(_ensure_vc_in_group(chat_id), timeout=4.0)
  except Exception:
    pass

  from pytgcalls.types import MediaStream

  is_local_file = os.path.exists(stream_url)
  ff_args = (
      ""
      if is_local_file
      else "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
  )
  if start_seconds > 0:
    ff_args = f"-ss {int(start_seconds)} {ff_args}".strip()

  try:
    from pytgcalls.types import AudioQuality, VideoQuality

    if is_video:
      stream = MediaStream(
          stream_url,
          audio_parameters=AudioQuality.HIGH,
          video_parameters=VideoQuality.SD_480p,
          ffmpeg_parameters=ff_args,
      )
    else:
      stream = MediaStream(
          stream_url,
          audio_parameters=AudioQuality.HIGH,
          video_flags=MediaStream.Flags.IGNORE,
          ffmpeg_parameters=ff_args,
      )
  except Exception:
    stream = MediaStream(stream_url)

  await asyncio.wait_for(vc_calls.play(chat_id, stream), timeout=15.0)


async def _mute_or_pause_vc(chat_id: int) -> tuple[bool, str]:
  if vc_calls is None:
    return False, "vc_calls not ready"
  last_err = ""
  for m_name in ("mute", "mute_stream", "pause", "pause_stream"):
    fn = getattr(vc_calls, m_name, None)
    if callable(fn):
      try:
        res = fn(chat_id)
        if asyncio.iscoroutine(res):
          await res
        return True, m_name
      except Exception as e:
        last_err = f"{m_name}: {e!r}"
  return False, last_err or "no supported mute/pause method"


async def _unmute_or_resume_vc(chat_id: int) -> tuple[bool, str]:
  if vc_calls is None:
    return False, "vc_calls not ready"
  last_err = ""
  for m_name in ("unmute", "unmute_stream", "resume", "resume_stream"):
    fn = getattr(vc_calls, m_name, None)
    if callable(fn):
      try:
        res = fn(chat_id)
        if asyncio.iscoroutine(res):
          await res
        return True, m_name
      except Exception as e:
        last_err = f"{m_name}: {e!r}"
  return False, last_err or "no supported unmute/resume method"


async def _stop_vc_call(chat_id: int):
  if vc_calls is None:
    return
  for method_name in ("leave_call", "leave_group_call", "stop"):
    fn = getattr(vc_calls, method_name, None)
    if callable(fn):
      try:
        res = fn(chat_id)
        if asyncio.iscoroutine(res):
          await res
        return
      except TypeError:
        try:
          res = fn()
          if asyncio.iscoroutine(res):
            await res
          return
        except Exception:
          pass
      except Exception:
        pass


def _cancel_tasks(chat_id: int):
  for d in (_auto_next_tasks, _progress_tasks):
    t = d.pop(chat_id, None)
    if t and not t.done():
      t.cancel()


def _extract_vc_stream_sync(query: str, is_video: bool = False):
  clients_to_try = [
      "mweb",
      "web_embedded",
      "tv_embedded",
      "ios",
      "android",
      "web",
  ]
  fmt_str = (
      "best[height<=480]/best"
      if is_video
      else "bestaudio[ext=m4a]/bestaudio/best"
  )
  last_exc = None

  for client_name in clients_to_try:
    ydl_opts = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "nocolor": True,
        "default_search": "ytsearch1",
        "format": fmt_str,
        "socket_timeout": 10,
        "retries": 1,
        "skip_download": True,
        "geo_bypass": True,
        "extractor_args": {
            "youtube": {
                "player_client": [client_name],
            }
        },
    }
    if YT_COOKIES_FILE and os.path.exists(YT_COOKIES_FILE):
      ydl_opts["cookiefile"] = YT_COOKIES_FILE
    if YT_PROXY and YT_PROXY.startswith(
        ("http://", "https://", "socks5://", "socks4://")
    ):
      ydl_opts["proxy"] = YT_PROXY

    try:
      with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(query, download=False)
        if "entries" in info and info["entries"]:
          info = info["entries"][0]
        title = info.get("title") or query
        duration = int(info.get("duration") or 0)
        watch_url = info.get("webpage_url") or ""
        thumb_url = info.get("thumbnail") or ""
        if (
            not thumb_url
            and isinstance(info.get("thumbnails"), list)
            and info["thumbnails"]
        ):
          thumb_url = info["thumbnails"][-1].get("url") or ""
        stream_url = info.get("url")
        if not stream_url:
          raise RuntimeError("Stream URL မရရှိပါ။")
        return {
            "stream_url": stream_url,
            "title": title,
            "duration": duration,
            "watch_url": watch_url,
            "thumb_url": thumb_url,
        }
    except Exception as exc:
      last_exc = exc

  raise last_exc or RuntimeError("Stream URL မရရှိပါ။")


async def _prefetch_next_track(chat_id: int, nxt_item: dict):
  if nxt_item.get("reply_media"):
    return
  key = (chat_id, nxt_item["query"])
  if key in prefetched_tracks:
    return
  try:
    loop = asyncio.get_running_loop()
    data = await asyncio.wait_for(
        loop.run_in_executor(
            None,
            _extract_vc_stream_sync,
            nxt_item["query"],
            nxt_item.get("is_video", False),
        ),
        timeout=20.0,
    )
    prefetched_tracks[key] = data
  except Exception:
    pass


async def _progress_ticker(
    chat_id: int,
    status_msg: types.Message,
    has_poster: bool,
    title: str,
    duration: int,
    requester_name: str,
    label: str,
    media_kind: str,
    start_elapsed: int,
    token: float,
):
  started_at = time.time()
  paused_accum = 0.0
  pause_started = None
  try:
    while True:
      await asyncio.sleep(3.0)
      cur = active_playback.get(chat_id)
      if not cur or cur.get("token") != token:
        return
      if cur.get("muted"):
        if pause_started is None:
          pause_started = time.time()
        continue
      if pause_started is not None:
        paused_accum += max(0.0, time.time() - pause_started)
        pause_started = None

      elapsed = start_elapsed + max(
          0, int(time.time() - started_at - paused_accum)
      )
      if duration > 0 and elapsed > duration:
        elapsed = duration
      q_left = len(chat_queues.get(chat_id, []))
      txt = format_vc_player_card(
          title,
          duration,
          requester_name,
          elapsed=elapsed,
          mode_label=label,
          queue_left=q_left,
          media_kind=media_kind,
      )
      try:
        if has_poster:
          await status_msg.edit_caption(
              caption=txt,
              parse_mode="HTML",
              reply_markup=player_control_keyboard(chat_id, is_muted=False),
          )
        else:
          await status_msg.edit_text(
              txt,
              parse_mode="HTML",
              reply_markup=player_control_keyboard(chat_id, is_muted=False),
          )
      except TelegramBadRequest as e:
        if "message is not modified" not in str(e).lower():
          return
      except Exception:
        return
      if duration > 0 and elapsed >= duration:
        return
  except asyncio.CancelledError:
    pass


async def _auto_next_worker(
    chat_id: int, reply_to_message: types.Message, wait_sec: int, token: float
):
  try:
    remaining = float(max(1, int(wait_sec)))
    prefetched_started = False
    while remaining > 0:
      cur = active_playback.get(chat_id)
      if not cur or cur.get("token") != token:
        return
      if cur.get("muted"):
        await asyncio.sleep(1.0)
        continue
      q = chat_queues.get(chat_id, [])
      if q and not prefetched_started and remaining <= 10.0:
        prefetched_started = True
        asyncio.create_task(_prefetch_next_track(chat_id, q[0]))
      step = min(1.0, remaining)
      await asyncio.sleep(step)
      remaining -= step

    cur = active_playback.get(chat_id)
    if not cur or cur.get("token") != token:
      return
    _cancel_tasks(chat_id)
    active_playback.pop(chat_id, None)
    q = chat_queues.get(chat_id, [])
    if q:
      nxt = q.pop(0)
      await _execute_vc_stream_request(
          chat_id,
          reply_to_message,
          nxt["query"],
          nxt["requester"],
          nxt["is_video"],
          from_auto_next=True,
          reply_media=nxt.get("reply_media"),
      )
  except asyncio.CancelledError:
    pass
  except Exception as e:
    logging.warning(f"Auto-next worker error: {e}")


async def _execute_vc_stream_request(
    chat_id: int,
    reply_to_message: types.Message,
    query: str,
    requester_name: str,
    is_video: bool,
    from_auto_next: bool = False,
    from_manual_skip: bool = False,
    start_seconds: int = 0,
    reply_media: dict | None = None,
):
  effective_video = (
      bool(reply_media["is_video"]) if reply_media else bool(is_video)
  )
  display_query = reply_media["title"] if reply_media else query
  media_kind = "ဇာတ်ကား/ဗီဒီယို" if effective_video else "သီချင်း"

  if (
      not from_auto_next
      and not from_manual_skip
      and start_seconds == 0
      and active_playback.get(chat_id, {}).get("playing")
  ):
    q = chat_queues.setdefault(chat_id, [])
    q.append({
        "query": display_query,
        "requester": requester_name,
        "is_video": effective_video,
        "reply_media": reply_media,
    })
    if len(q) == 1:
      asyncio.create_task(_prefetch_next_track(chat_id, q[0]))
    q_card = format_queue_added_card(
        len(q), display_query, "", 0, requester_name
    )
    await reply_to_message.answer(
        q_card, parse_mode="HTML", reply_markup=player_control_keyboard(chat_id)
    )
    return

  _cancel_tasks(chat_id)
  token = time.time()
  active_playback[chat_id] = {
      "playing": True,
      "muted": False,
      "query": display_query,
      "token": token,
  }

  status_msg = await reply_to_message.answer(
      f"⚡ <b>{html.escape(display_query)}</b> ({media_kind}) ကို VC ကနေ"
      " တန်းဖွင့်နေပါသည်...",
      parse_mode="HTML",
  )

  try:
    vc_ok = await ensure_vc_ready()
    if not vc_ok:
      active_playback.pop(chat_id, None)
      await status_msg.edit_text(
          "❌ VC Account ချိတ်ဆက်မရပါ:"
          f" <code>{html.escape(VC_LAST_ERROR[:180])}</code>",
          parse_mode="HTML",
      )
      return

    thumb_url = ""
    if reply_media:
      stream_url = await _download_telegram_reply_media(reply_media)
      title = reply_media["title"]
      duration = int(reply_media.get("duration") or 0)
    else:
      cache_key = (chat_id, query)
      cached = (
          prefetched_tracks.pop(cache_key, None)
          if start_seconds == 0
          else None
      )
      if cached:
        stream_url = cached["stream_url"]
        title = cached["title"]
        duration = cached["duration"]
        thumb_url = cached["thumb_url"]
      else:
        loop = asyncio.get_running_loop()
        data = await asyncio.wait_for(
            loop.run_in_executor(
                None, _extract_vc_stream_sync, query, effective_video
            ),
            timeout=25.0,
        )
        stream_url = data["stream_url"]
        title = data["title"]
        duration = data["duration"]
        thumb_url = data["thumb_url"]

    last_media_by_chat[chat_id] = {
        "query": query,
        "title": title,
        "duration": duration,
        "requester": requester_name,
        "is_video": effective_video,
        "reply_media": reply_media,
    }

    vc_joined = False
    vc_err_msg = ""
    try:
      await _join_and_play_vc(
          chat_id,
          stream_url,
          is_video=effective_video,
          start_seconds=start_seconds,
      )
      vc_joined = True
    except Exception as vc_play_err:
      vc_err_msg = re.sub(r"\x1b\[[0-9;]*m", "", repr(vc_play_err))
      logging.warning(f"VC play error: {vc_err_msg}")

    q_left = len(chat_queues.get(chat_id, []))
    if start_seconds > 0:
      label = f"Seek {start_seconds}s မှ VC ကနေ ပြန်ဖွင့်နေပါပြီ"
    elif from_auto_next:
      label = "နောက်တစ်ပုဒ် VC ကနေ တန်းဆက်ဖွင့်နေပါပြီ"
    else:
      label = "VC ကနေ တိုက်ရိုက်ဖွင့်နေပါပြီ"

    card_txt = format_vc_player_card(
        title,
        duration,
        requester_name,
        elapsed=start_seconds,
        mode_label=label,
        queue_left=q_left,
        media_kind=media_kind,
    )
    if not vc_joined:
      card_txt += (
          "\n⚠️ <b>VC တက်မရသေးပါ:</b>"
          f" <code>{html.escape(vc_err_msg[:160])}</code>"
      )

    card_msg = status_msg
    has_poster = False
    if thumb_url:
      try:
        card_msg = await asyncio.wait_for(
            reply_to_message.answer_photo(
                photo=thumb_url,
                caption=card_txt,
                parse_mode="HTML",
                reply_markup=player_control_keyboard(chat_id, is_muted=False),
            ),
            timeout=5.0,
        )
        has_poster = True
        try:
          await status_msg.delete()
        except Exception:
          pass
      except Exception:
        await status_msg.edit_text(
            card_txt,
            parse_mode="HTML",
            reply_markup=player_control_keyboard(chat_id, is_muted=False),
        )
    else:
      await status_msg.edit_text(
          card_txt,
          parse_mode="HTML",
          reply_markup=player_control_keyboard(chat_id, is_muted=False),
      )

    _progress_tasks[chat_id] = asyncio.create_task(
        _progress_ticker(
            chat_id,
            card_msg,
            has_poster,
            title,
            duration,
            requester_name,
            label,
            media_kind,
            start_seconds,
            token,
        )
    )

    rem_dur = max(0, duration - start_seconds) if duration > 0 else 0
    if rem_dur > 0:
      _auto_next_tasks[chat_id] = asyncio.create_task(
          _auto_next_worker(chat_id, reply_to_message, rem_dur, token)
      )
  except asyncio.TimeoutError:
    _cancel_tasks(chat_id)
    active_playback.pop(chat_id, None)
    await status_msg.edit_text(
        "⏱️ <b>YouTube Link ရှာဖွေချိန် ကြာသွားပါသည်။</b> နာမည်ကို ထပ်ရိုက်ပြီး"
        " စမ်းကြည့်ပါခင်ဗျာ။",
        parse_mode="HTML",
    )
  except Exception as e:
    _cancel_tasks(chat_id)
    active_playback.pop(chat_id, None)
    clean_err = re.sub(r"\x1b\[[0-9;]*m", "", str(e))
    await status_msg.edit_text(
        f"❌ <b>ဖွင့်မရပါ:</b> <code>{html.escape(clean_err[:180])}</code>",
        parse_mode="HTML",
    )


async def _do_vc_mute(chat_id: int, target_msg: types.Message):
  cur = active_playback.get(chat_id)
  if not cur or not cur.get("playing"):
    return await target_msg.answer("ℹ️ လက်ရှိ VC မှာ ဖွင့်ထားတာ မရှိပါ။")
  ok, info = await _mute_or_pause_vc(chat_id)
  cur["muted"] = True
  note = (
      f" (<code>{html.escape(info)}</code>)"
      if ok
      else f" (⚠️ <code>{html.escape(info[:120])}</code>)"
  )
  await target_msg.answer(
      f"🎙️ <b>VC သီချင်းအသံကို ခေတ္တ Mute/ရပ်လိုက်ပါပြီ{note} — အခု စကားပြောလို့"
      " ရပါပြီ!</b>\nစကားပြောပြီးရင် အောက်ပါခလုတ်ကို နှိပ်ပြီး ပြန်ဖွင့်ပါ။",
      parse_mode="HTML",
      reply_markup=player_control_keyboard(chat_id, is_muted=True),
  )


async def _do_vc_unmute(chat_id: int, target_msg: types.Message):
  cur = active_playback.get(chat_id)
  if not cur or not cur.get("playing"):
    return await target_msg.answer("ℹ️ ပြန်ဖွင့်ရန် လက်ရှိ Stream မရှိပါ။")
  ok, info = await _unmute_or_resume_vc(chat_id)
  cur["muted"] = False
  note = (
      f" (<code>{html.escape(info)}</code>)"
      if ok
      else f" (⚠️ <code>{html.escape(info[:120])}</code>)"
  )
  await target_msg.answer(
      f"🔊 <b>VC ကနေ ပြန်ဖွင့်ပေးနေပါပြီ!{note}</b>",
      parse_mode="HTML",
      reply_markup=player_control_keyboard(chat_id, is_muted=False),
  )


@dp.message(Command("vcmute", "pause"))
async def cmd_vcmute(message: types.Message):
  asyncio.create_task(_do_vc_mute(message.chat.id, message))


@dp.message(Command("vcunmute", "resume"))
async def cmd_vcunmute(message: types.Message):
  asyncio.create_task(_do_vc_unmute(message.chat.id, message))


@dp.callback_query(F.data.startswith("vc_mute_"))
async def cb_vc_mute(call: types.CallbackQuery):
  chat_id = int(call.data.split("_")[2])
  await call.answer("🎙️ စကားပြောရန် Mute လိုက်ပါပြီ")
  asyncio.create_task(_do_vc_mute(chat_id, call.message))


@dp.callback_query(F.data.startswith("vc_unmute_"))
async def cb_vc_unmute(call: types.CallbackQuery):
  chat_id = int(call.data.split("_")[2])
  await call.answer("🔊 ပြန်ဖွင့်နေပါပြီ")
  asyncio.create_task(_do_vc_unmute(chat_id, call.message))


@dp.message(Command("song", "play"))
async def cmd_song(message: types.Message):
  asyncio.create_task(
      add_user(
          message.from_user,
          chat_id=message.chat.id if message.chat.type != "private" else None,
      )
  )
  parts = message.text.split(maxsplit=1)
  query_txt = parts[1].strip() if len(parts) >= 2 else ""
  reply_media = _extract_reply_media_meta(message.reply_to_message)

  if not query_txt and not reply_media:
    return await message.answer(
        "🎵 <b>VC သီချင်းဖွင့်ရန်</b>\n"
        "• <code>/play သီချင်းနာမည်</code>\n"
        "• သို့မဟုတ် Audio / Video ဖိုင်ကို <b>Reply</b> လုပ်ပြီး"
        " <code>/play</code> ရိုက်ပါ။",
        parse_mode="HTML",
    )
  req_name = message.from_user.full_name or message.from_user.first_name or "User"
  asyncio.create_task(
      _execute_vc_stream_request(
          message.chat.id,
          message,
          query_txt or (reply_media["title"] if reply_media else ""),
          req_name,
          is_video=False,
          reply_media=reply_media,
      )
  )


@dp.message(Command("movie", "watch", "vplay"))
async def cmd_vplay(message: types.Message):
  asyncio.create_task(
      add_user(
          message.from_user,
          chat_id=message.chat.id if message.chat.type != "private" else None,
      )
  )
  parts = message.text.split(maxsplit=1)
  query_txt = parts[1].strip() if len(parts) >= 2 else ""
  reply_media = _extract_reply_media_meta(message.reply_to_message)

  if not query_txt and not reply_media:
    return await message.answer(
        "📹 <b>VC ဇာတ်ကား / ဗီဒီယို တက်ဖွင့်ရန်</b>\n"
        "• <code>/vplay ဇာတ်ကားနာမည် သို့မဟုတ် Link</code>\n"
        "• သို့မဟုတ် Video / Audio ဖိုင်ကို <b>Reply</b> လုပ်ပြီး"
        " <code>/vplay</code> ရိုက်ပါ။",
        parse_mode="HTML",
    )
  req_name = message.from_user.full_name or message.from_user.first_name or "User"
  asyncio.create_task(
      _execute_vc_stream_request(
          message.chat.id,
          message,
          query_txt or (reply_media["title"] if reply_media else ""),
          req_name,
          is_video=True,
          reply_media=reply_media,
      )
  )


@dp.message(Command("queue"))
async def cmd_queue(message: types.Message):
  q = chat_queues.get(message.chat.id, [])
  cur = active_playback.get(message.chat.id)
  lines = ["🎶 <b>VC PLAYBACK QUEUE</b>\n━━━━━━━━━━━━━━━━━━━━"]
  if cur and cur.get("playing"):
    lines.append(
        "▶️ <b>လက်ရှိ VC မှာ ဖွင့်နေတာ:</b>"
        f" {html.escape(cur.get('query', ''))}"
    )
  if q:
    for idx, item in enumerate(q, 1):
      lines.append(
          f"{idx}. {html.escape(item['query'])}"
          f" <i>({html.escape(item['requester'])})</i>"
      )
  else:
    lines.append("Queue ထဲ စောင့်နေသော ပုဒ် မရှိပါ။")
  await message.answer(
      "\n".join(lines),
      parse_mode="HTML",
      reply_markup=player_control_keyboard(message.chat.id),
  )


@dp.message(Command("seek"))
async def cmd_seek(message: types.Message):
  parts = message.text.split()
  if len(parts) < 2 or not parts[1].isdigit():
    return await message.answer(
        "⏩ သုံးပုံ: <code>/seek 30</code> (၃၀ စက္ကန့်နေရာမှ VC ဖွင့်ရန်)",
        parse_mode="HTML",
    )
  sec = int(parts[1])
  last_item = last_media_by_chat.get(message.chat.id)
  if not last_item:
    return await message.answer("အရင် VC မှာ ဖွင့်ထားတဲ့ သီချင်း/ဇာတ်ကား မရှိသေးပါ။")
  await message.answer(
      f"ℹ️ ပြန်ဖွင့်ပြန်ဖြေ အနေဖြင့် <code>{sec}s</code> နေရာမှ စတင်ဖွင့်ပေးနေပါသည်။",
      parse_mode="HTML",
  )
  asyncio.create_task(
      _execute_vc_stream_request(
          message.chat.id,
          message,
          last_item["query"],
          last_item["requester"],
          last_item["is_video"],
          from_manual_skip=True,
          start_seconds=sec,
          reply_media=last_item.get("reply_media"),
      )
  )


async def _do_manual_skip(chat_id: int, status_target):
  _cancel_tasks(chat_id)
  active_playback.pop(chat_id, None)
  q = chat_queues.get(chat_id, [])
  await _stop_vc_call(chat_id)
  if q:
    nxt = q.pop(0)
    await status_target.answer(
        f"⏭️ <b>ကျော်လိုက်ပါပြီ!</b> နောက်ပုဒ်: <b>{html.escape(nxt['query'])}</b>",
        parse_mode="HTML",
    )
    await _execute_vc_stream_request(
        chat_id,
        status_target,
        nxt["query"],
        nxt["requester"],
        nxt["is_video"],
        from_manual_skip=True,
        reply_media=nxt.get("reply_media"),
    )
  else:
    await status_target.answer(
        "⏭️ <b>ကျော်လိုက်ပါပြီ!</b> Queue ထဲ ထပ်ဖွင့်စရာ မရှိတော့ပါ။",
        parse_mode="HTML",
    )


async def _do_manual_stop(chat_id: int, status_target):
  _cancel_tasks(chat_id)
  active_playback.pop(chat_id, None)
  chat_queues[chat_id] = []
  await _stop_vc_call(chat_id)
  _cleanup_cached_files()
  await status_target.answer(
      "⏹️ <b>ရပ်လိုက်ပါပြီ!</b> VC မှ ထွက်ပြီး Queue ကို ရှင်းလိုက်ပါပြီ။",
      parse_mode="HTML",
  )


@dp.message(Command("skip"))
async def cmd_skip(message: types.Message):
  asyncio.create_task(_do_manual_skip(message.chat.id, message))


@dp.message(Command("vstop", "stopvc"))
async def cmd_vstop(message: types.Message):
  asyncio.create_task(_do_manual_stop(message.chat.id, message))


@dp.callback_query(F.data.startswith("vc_skip_"))
async def cb_vc_skip(call: types.CallbackQuery):
  chat_id = int(call.data.split("_")[2])
  await call.answer("⏭️ ကျော်နေပါပြီ...")
  asyncio.create_task(_do_manual_skip(chat_id, call.message))


@dp.callback_query(F.data.startswith("vc_stop_"))
async def cb_vc_stop(call: types.CallbackQuery):
  chat_id = int(call.data.split("_")[2])
  await call.answer("⏹️ ရပ်နေပါပြီ...")
  asyncio.create_task(_do_manual_stop(chat_id, call.message))


@dp.message(Command("f", "fw"))
async def cmd_forward_reply(message: types.Message):
  if not message.reply_to_message:
    return await message.answer(
        "↪️ <b>Forward ချ / စာထောက် ပို့ရန်</b>\n"
        "ဇာတ်ကား / ဗီဒီယို / စာတစ်ခုခုကို <b>Reply (စာထောက်)</b> လုပ်ပြီး"
        " <code>/f</code> (သို့) <code>/fw</code> ရိုက်ပါ။",
        parse_mode="HTML",
    )
  parts = message.text.split(maxsplit=1)
  dest_chat_id = message.chat.id
  if len(parts) >= 2 and parts[1].strip():
    try:
      dest_chat_id = int(parts[1].strip())
    except ValueError:
      return await message.answer(
          "❌ Chat ID မှန်ကန်စွာ ထည့်ပါ။", parse_mode="HTML"
      )
  try:
    await message.reply_to_message.forward(chat_id=dest_chat_id)
    if dest_chat_id != message.chat.id:
      await message.answer(
          f"✅ Chat <code>{dest_chat_id}</code> ဆီ Forward ချပြီးပါပြီ။",
          parse_mode="HTML",
      )
  except Exception as e:
    await message.answer(
        f"❌ Forward ချမရပါ: <code>{html.escape(str(e)[:120])}</code>",
        parse_mode="HTML",
    )


@dp.message(Command("vcstatus"))
async def cmd_vcstatus(message: types.Message):
  ok = await ensure_vc_ready()
  me_info = "ချိတ်ဆက်မရသေးပါ"
  if ok and vc_app is not None:
    me = await vc_app.get_me()
    me_info = f"{me.first_name} (ID: <code>{me.id}</code>)"
  await message.answer(
      "🎙️ <b>VC CLIENT STATUS</b>\n"
      "━━━━━━━━━━━━━━━━━━━━\n"
      f"• အခြေအနေ: <b>{'CONNECTED ✅' if ok else 'DISCONNECTED ❌'}</b>\n"
      f"• Account: {me_info}\n"
      f"• Last Error: <code>{html.escape(VC_LAST_ERROR or 'None')}</code>",
      parse_mode="HTML",
  )


# ==========================================
# 💎 KEYBOARDS & START / HELP
# ==========================================
def start_user_keyboard():
  return InlineKeyboardMarkup(
      inline_keyboard=[[
          InlineKeyboardButton(
              text="📖 အသုံးပြုနည်း", callback_data="user_help_main"
          ),
          InlineKeyboardButton(
              text="📩 Owner သို့ ဆက်သွယ်ရန်", url=OWNER_CONTACT_URL
          ),
      ]]
  )


def owner_keyboard():
  return InlineKeyboardMarkup(
      inline_keyboard=[
          [
              InlineKeyboardButton(
                  text="📊 Users & GPs", callback_data="stats"
              ),
              InlineKeyboardButton(
                  text="💎 Premium Control", callback_data="prem_manage"
              ),
          ],
          [
              InlineKeyboardButton(
                  text="📢 Global Broadcast (စာ / ပုံ / Forward)",
                  callback_data="broadcast",
              )
          ],
          [
              InlineKeyboardButton(
                  text="🔒 Emergency Lock All", callback_data="lock_all"
              ),
              InlineKeyboardButton(
                  text="🔓 Unlock All GPs", callback_data="unlock_all"
              ),
          ],
          [
              InlineKeyboardButton(
                  text="📩 Owner သို့ ဆက်သွယ်ရန်", url=OWNER_CONTACT_URL
              )
          ],
      ]
  )


def welcome_keyboard():
  return InlineKeyboardMarkup(
      inline_keyboard=[[
          InlineKeyboardButton(
              text="📩 Owner သို့ ဆက်သွယ်ရန်", url=OWNER_CONTACT_URL
          )
      ]]
  )


def welcome_setup_keyboard(chat_id: int):
  return InlineKeyboardMarkup(
      inline_keyboard=[
          [
              InlineKeyboardButton(
                  text="🗑️ Remove message", callback_data=f"wel_rem_{chat_id}"
              )
          ],
          [
              InlineKeyboardButton(
                  text="✖️ Cancel", callback_data=f"wel_can_{chat_id}"
              )
          ],
      ]
  )


def user_help_keyboard():
  return InlineKeyboardMarkup(
      inline_keyboard=[
          [
              InlineKeyboardButton(
                  text="👋 Welcome & Rules", callback_data="help_welcome"
              ),
              InlineKeyboardButton(
                  text="👮 Admin & TagAll", callback_data="help_admin"
              ),
          ],
          [
              InlineKeyboardButton(
                  text="🛡️ Security & Filter", callback_data="help_security"
              ),
              InlineKeyboardButton(
                  text="🎬 VC & Queue", callback_data="help_music"
              ),
          ],
          [
              InlineKeyboardButton(
                  text="📩 Owner သို့ ဆက်သွယ်ရန်", url=OWNER_CONTACT_URL
              ),
              InlineKeyboardButton(
                  text="✖️ Close Menu", callback_data="help_close"
              ),
          ],
      ]
  )


def owner_help_keyboard():
  return InlineKeyboardMarkup(
      inline_keyboard=[
          [
              InlineKeyboardButton(
                  text="👋 Welcome & Rules", callback_data="help_welcome"
              ),
              InlineKeyboardButton(
                  text="👮 Admin & TagAll", callback_data="help_admin"
              ),
          ],
          [
              InlineKeyboardButton(
                  text="🛡️ Security & Filter", callback_data="help_security"
              ),
              InlineKeyboardButton(
                  text="🎬 VC & Queue", callback_data="help_music"
              ),
          ],
          [
              InlineKeyboardButton(
                  text="👑 Owner Guide", callback_data="help_owner"
              ),
              InlineKeyboardButton(
                  text="📩 Owner သို့ ဆက်သွယ်ရန်", url=OWNER_CONTACT_URL
              ),
          ],
          [
              InlineKeyboardButton(
                  text="✖️ Close Menu", callback_data="help_close"
              )
          ],
      ]
  )


def get_help_kb_for_user(user_id: int):
  return owner_help_keyboard() if user_id == OWNER_ID else user_help_keyboard()


@dp.message(Command("start"))
async def cmd_start(message: types.Message):
  asyncio.create_task(add_user(message.from_user))
  user_name = html.escape(
      message.from_user.full_name or message.from_user.first_name or "User"
  )
  text = (
      "❖ <b>Fracking Gways</b> ❖\n"
      "━━━━━━━━━━━━━━━━━━━━\n"
      f"မင်္ဂလာပါ <b>{user_name}</b> ခင်ဗျာ။ ✨\n\n"
      "ကျွန်တော်သည် သင့် Group များကို လုံခြုံမှု၊ စည်းစနစ်ကျမှုနှင့် အဆင့်မြင့်"
      " ထိန်းချုပ်မှုများ ပေးစွမ်းနိုင်သော <b>Elite Group Guard Bot</b>"
      " ဖြစ်ပါသည်။\n\n"
      "• ကိုယ်တိုင် စိတ်ကြိုက်ပြင်နိုင်သော Welcome / Leave / Banner\n"
      "• Anti-Link, Anti-Spam, Anti-18+ &amp; Anti-RP Lock နဲ့ဆိုင်တာအကုန် Ban"
      " ပေးပါတယ်\n"
      "• Admin-Only လူခေါ်စနစ် (<code>/all</code>, <code>@all</code>)\n"
      "• VC မှာပဲ သီချင်း/ဇာတ်ကား ဖွင့် + စကားပြော Mute/Unmute + မြန်မာ"
      " Auto-Reply\n\n"
      "❤️ <i>အသုံးပြုပေးသည့်အတွက် အထူးကျေးဇူးတင်ပါသည်။</i>"
  )
  if message.from_user.id == OWNER_ID:
    await message.answer(
        text + "\n\n👑 <b>SUPREME OWNER CONTROL PANEL</b>",
        parse_mode="HTML",
        reply_markup=owner_keyboard(),
    )
  else:
    await message.answer(
        text, parse_mode="HTML", reply_markup=start_user_keyboard()
    )


@dp.message(Command("help"))
async def cmd_help(message: types.Message):
  intro = (
      f"📖 <b>{BRAND_NAME} — GUIDE MENU</b>\n"
      "━━━━━━━━━━━━━━━━━━━━\n"
      "သိလိုသော ကဏ္ဍခလုတ်ကို နှိပ်ပြီး အသုံးပြုနည်းကို ကြည့်ရှုနိုင်ပါသည်။\n\n"
      "<i>⚠️ Group ထဲတွင် အပြည့်အဝ အလုပ်လုပ်ရန် Bot ကို <b>Admin</b>"
      " ပေးထားရပါမည်။</i>\n\n"
      "❤️ <i>အသုံးပြုပေးကြသော Admin နှင့် Member အားလုံးကို ကျေးဇူးတင်ပါသည်။</i>"
  )
  await message.answer(
      intro,
      parse_mode="HTML",
      reply_markup=get_help_kb_for_user(message.from_user.id),
  )


@dp.callback_query(F.data.in_({"help_back", "user_help_main"}))
async def cb_help_back(call: types.CallbackQuery):
  intro = (
      f"📖 <b>{BRAND_NAME} — GUIDE MENU</b>\n"
      "━━━━━━━━━━━━━━━━━━━━\n"
      "သိလိုသော ကဏ္ဍခလုတ်ကို နှိပ်ပြီး အသုံးပြုနည်းကို ကြည့်ရှုနိုင်ပါသည်။\n\n"
      "❤️ <i>အသုံးပြုပေးကြသော Admin နှင့် Member အားလုံးကို ကျေးဇူးတင်ပါသည်။</i>"
  )
  await safe_edit_message(
      call, intro, reply_markup=get_help_kb_for_user(call.from_user.id)
  )


@dp.callback_query(F.data == "help_music")
async def cb_help_music(call: types.CallbackQuery):
  text = (
      "🎬 <b>VC သီချင်း / ဇာတ်ကား / စကားပြော MUTE &amp; QUEUE</b>\n"
      "━━━━━━━━━━━━━━━━━━━━\n"
      "• <code>/play</code> / <code>/song</code> — VC ပေါ် သီချင်းတက်ဖွင့်ရန်"
      " (Audio ဖိုင် Reply ပြီးလည်း သုံးနိုင်)\n"
      "• <code>/vplay</code> / <code>/movie</code> — VC ပေါ် ဇာတ်ကား/ဗီဒီယို"
      " တက်ဖွင့်ရန် (Video/Audio ဖိုင် Reply ပြီးလည်း သုံးနိုင်)\n"
      "• <code>/vcmute</code> / <code>/pause</code> (သို့)"
      " <code>စကားပြောမယ်</code> — စကားပြောရန် ခေတ္တ Mute\n"
      "• <code>/vcunmute</code> / <code>/resume</code> (သို့)"
      " <code>ဆက်ဖွင့်မယ်</code> — ပြန်ဖွင့်ရန်\n"
      "• <code>/queue</code> — Queue စာရင်းကြည့်ရန်\n"
      "• <code>/skip</code> / <code>/vstop</code> — ကျော်ရန် / ရပ်ရန်\n"
      "• <code>/seek 30</code> — ၃၀ စက္ကန့်နေရာမှ ပြန်တက်ဖွင့်ရန်"
  )
  kb = InlineKeyboardMarkup(
      inline_keyboard=[
          [InlineKeyboardButton(text="⬅️ Back", callback_data="help_back")]
      ]
  )
  await safe_edit_message(call, text, reply_markup=kb)


@dp.callback_query(F.data == "help_welcome")
async def cb_help_welcome(call: types.CallbackQuery):
  text = (
      "👋 <b>WELCOME, BANNER &amp; RULES</b>\n"
      "━━━━━━━━━━━━━━━━━━━━\n"
      "• <code>/setwelcome</code> — Interactive Welcome Setup ဖွင့်ရန်\n"
      "• <code>/setwelcome စာသား</code> — ကြိုဆိုစာ တိုက်ရိုက်ပြင်ရန်\n"
      "• <code>/setleave စာသား</code> — ထွက်ခွာစာပြင်ရန်\n"
      "• <code>/setphoto</code> — ပုံကို Reply လုပ်ပြီး Welcome Banner ထည့်ရန်\n"
      "• <code>/setrules စာသား</code> — Group စည်းကမ်းသတ်မှတ်ရန်\n"
      "• <code>/rules</code> — Group စည်းကမ်းကြည့်ရန်"
  )
  kb = InlineKeyboardMarkup(
      inline_keyboard=[
          [InlineKeyboardButton(text="⬅️ Back", callback_data="help_back")]
      ]
  )
  await safe_edit_message(call, text, reply_markup=kb)


@dp.callback_query(F.data == "help_admin")
async def cb_help_admin(call: types.CallbackQuery):
  text = (
      "👮 <b>ADMIN MODERATION &amp; TAGALL</b>\n"
      "━━━━━━━━━━━━━━━━━━━━\n"
      "• <code>/all စာသား</code> (သို့) <code>@all</code> — <b>Admin"
      " များသာ</b> Member များကို လူခေါ်ရန်\n"
      "• Reply + <code>/warn</code> — Warn ပေးရန် (၃ ကြိမ်ပြည့်လျှင် ၂၄ နာရီ"
      " Mute)\n"
      "• Reply + <code>/unwarn</code> — Warn ရှင်းရန်\n"
      "• Reply + <code>/mute</code> — ၁ နာရီ Mute လုပ်ရန်\n"
      "• Reply + <code>/unmute</code> — Mute ပြန်ဖြုတ်ရန်\n"
      "• Reply + <code>/kick</code> — Group ထဲမှ ထုတ်ရန်\n"
      "• Reply + <code>/ban</code> / <code>/unban</code> — Ban / Unban"
      " လုပ်ရန်\n"
      "• Reply + <code>/report</code> (သို့) <code>@admin</code> — Admin ဆီ"
      " တိုင်ကြားရန်"
  )
  kb = InlineKeyboardMarkup(
      inline_keyboard=[
          [InlineKeyboardButton(text="⬅️ Back", callback_data="help_back")]
      ]
  )
  await safe_edit_message(call, text, reply_markup=kb)


@dp.callback_query(F.data == "help_security")
async def cb_help_security(call: types.CallbackQuery):
  text = (
      "🛡️ <b>SECURITY, MULTI-LINE SPAM &amp; FILTER</b>\n"
      "━━━━━━━━━━━━━━━━━━━━\n"
      "<b>Multi-Line Spam List</b>\n"
      "• <code>/addspam</code> (အပေါ်အောက် စာကြောင်းများ) — Spam စာရင်းထည့်ရန်\n"
      "• <code>/delspam စာသား</code> — Spam စာရင်းမှ ဖျက်ရန်\n"
      "• <code>/listspam</code> — Spam စာရင်းကြည့်ရန်\n\n"
      "<b>Auto Shield</b>\n"
      "• Link → ဖျက်ချ + ၁ နာရီ Mute\n"
      "• Spam (၃ စက္ကန့်အတွင်း ၄ စောင်) → ဖျက်ချ\n"
      "• 18+ စာ / Caption / Sticker → ဖျက်ချ + ၂၄ နာရီ Mute\n\n"
      "<b>Toggle Shields</b>\n"
      "• <code>/captcha on|off</code> — ဝင်လာသူ ခလုတ်နှိပ်စစ်ဆေးရန်\n"
      "• <code>/antiforward on|off</code> — Forward ပိတ်ရန်\n"
      "• <code>/nightmode on|off</code> — ည ၁၂:၀၀ - မနက် ၆:၀၀ Lock\n"
      "• <code>/filter စကားလုံး | မြန်မာအဖြေ</code> — မြန်မာ Auto-Reply ထည့်ရန်\n"
      "• <code>/stop စကားလုံး</code> — Filter ဖျက်ရန်"
  )
  kb = InlineKeyboardMarkup(
      inline_keyboard=[
          [InlineKeyboardButton(text="⬅️ Back", callback_data="help_back")]
      ]
  )
  await safe_edit_message(call, text, reply_markup=kb)


@dp.callback_query(F.data == "help_owner")
async def cb_help_owner(call: types.CallbackQuery):
  if call.from_user.id != OWNER_ID:
    return await call.answer("Owner သီးသန့် အပိုင်းဖြစ်ပါသည်။", show_alert=True)
  text = (
      "👑 <b>OWNER PANEL &amp; PREMIUM</b>\n"
      "━━━━━━━━━━━━━━━━━━━━\n"
      "• <code>/start</code> — Owner Panel ခလုတ်များ ဖွင့်ရန်\n"
      "• <b>📊 Users &amp; GPs</b> — User အရေအတွက်၊ GP နာမည်နှင့် Link ကြည့်ရန်\n"
      "• <b>💎 Premium Control</b> — ခလုတ်နှိပ်ပြီး Premium ON/OFF\n"
      "• <b>📢 Global Broadcast</b> — GP အားလုံးဆီ စာ/ပုံ/Forward ပို့ရန်\n"
      "• <b>🔒 Emergency Lock All / 🔓 Unlock All</b> — GP အားလုံး"
      " Lock/Unlock\n"
      "• <code>/addprem &lt;chat_id&gt;</code> &amp; <code>/delprem"
      " &lt;chat_id&gt;</code>"
  )
  kb = InlineKeyboardMarkup(
      inline_keyboard=[
          [InlineKeyboardButton(text="⬅️ Back", callback_data="help_back")]
      ]
  )
  await safe_edit_message(call, text, reply_markup=kb)


@dp.callback_query(F.data == "help_close")
async def cb_help_close(call: types.CallbackQuery):
  try:
    await call.message.delete()
  except Exception:
    pass


# ==========================================
# ⚙️ GROUP SETTINGS, MULTI-LINE SPAM, FILTER & MODERATION
# ==========================================
@dp.message(Command("addspam"))
async def cmd_addspam(message: types.Message):
  if message.chat.type == "private":
    return await message.answer("ဒီ Command ကို Group ထဲမှာပဲ သုံးပါ။")
  if not await is_admin(message.chat.id, message.from_user.id):
    return await message.answer("⛔ Admin များသာ ထည့်နိုင်ပါသည်။")

  raw_lines = (message.text or "").split("\n")[1:]
  added = 0
  async with aiosqlite.connect(DB_PATH) as db:
    for line in raw_lines:
      clean = line.strip().lower()
      if clean:
        await db.execute(
            "INSERT OR IGNORE INTO spam_words (chat_id, phrase) VALUES (?, ?)",
            (message.chat.id, clean),
        )
        added += 1
    await db.commit()

  if added == 0:
    return await message.answer(
        "📝 <b>Multi-Line Spam ထည့်ရန်:</b>\n"
        "<code>/addspam\nspam စာကြောင်း ၁\nspam စာကြောင်း ၂</code>",
        parse_mode="HTML",
    )
  await message.answer(
      f"✅ Spam စာကြောင်း <b>{added}</b> ကြောင်းကို အပေါ်အောက်"
      " ထည့်ပြီးပါပြီ။",
      parse_mode="HTML",
  )


@dp.message(Command("delspam"))
async def cmd_delspam(message: types.Message):
  if message.chat.type == "private":
    return
  if not await is_admin(message.chat.id, message.from_user.id):
    return
  parts = (message.text or "").split(maxsplit=1)
  if len(parts) < 2 or not parts[1].strip():
    return await message.answer(
        "ဥပမာ: <code>/delspam ဖျက်လိုသော စာသား</code>", parse_mode="HTML"
    )
  phrase = parts[1].strip().lower()
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "DELETE FROM spam_words WHERE chat_id = ? AND phrase = ?",
        (message.chat.id, phrase),
    )
    await db.commit()
  await message.answer(
      f"🗑️ <code>{html.escape(phrase)}</code> ကို Spam စာရင်းမှ"
      " ဖျက်လိုက်ပါပြီ။",
      parse_mode="HTML",
  )


@dp.message(Command("listspam"))
async def cmd_listspam(message: types.Message):
  if message.chat.type == "private":
    return
  if not await is_admin(message.chat.id, message.from_user.id):
    return
  async with aiosqlite.connect(DB_PATH) as db:
    async with db.execute(
        "SELECT phrase FROM spam_words WHERE chat_id = ?", (message.chat.id,)
    ) as cur:
      rows = await cur.fetchall()
  if not rows:
    return await message.answer("ℹ️ ဒီ Group မှာ Spam စာရင်း မရှိသေးပါ။")
  items = "\n".join(
      [f"{idx}. <code>{html.escape(p)}</code>" for idx, (p,) in enumerate(rows, 1)]
  )
  await message.answer(
      f"🛡️ <b>GROUP SPAM LIST ({len(rows)})</b>\n━━━━━━━━━━━━━━━━━━━━\n{items}",
      parse_mode="HTML",
  )


@dp.message(Command("setwelcome"))
async def cmd_setwelcome(message: types.Message, state: FSMContext):
  if message.chat.type == "private":
    return await message.answer("ဒီ Command ကို Group ထဲမှာပဲ သုံးပါ။")
  if not await is_admin(message.chat.id, message.from_user.id):
    return await message.answer("⛔ Admin များသာ ပြင်ဆင်နိုင်ပါသည်။")
  await save_group(message.chat)

  val = message.text.split(maxsplit=1)
  if len(val) >= 2 and val[1].strip():
    async with aiosqlite.connect(DB_PATH) as db:
      await db.execute(
          "UPDATE groups SET welcome_msg = ? WHERE chat_id = ?",
          (val[1].strip(), message.chat.id),
      )
      await db.commit()
    return await message.answer(
        "✦ <b>Welcome Message</b> ကို အောင်မြင်စွာ ပြင်ဆင်ပြီးပါပြီ။",
        parse_mode="HTML",
    )

  await state.set_state(WelcomeSetupState.waiting_for_welcome)
  await state.update_data(target_chat_id=message.chat.id)
  guide_text = (
      "Admin, send now the message you want to set!\n\n"
      "You can use HTML and:\n"
      "• <code>{ID}</code> = user ID\n"
      "• <code>{NAME}</code> = user name\n"
      "• <code>{SURNAME}</code> = user surname\n"
      "• <code>{NAMESURNAME}</code> = name and surname\n"
      "• <code>{LANG}</code> = user language\n"
      "• <code>{DATE}</code> = current date\n"
      "• <code>{TIME}</code> = current time\n"
      "• <code>{WEEKDAY}</code> = week day\n"
      "• <code>{MENTION}</code> = link to the user profile\n"
      "• <code>{USERNAME}</code> = username\n"
      "• <code>{GROUPNAME}</code> = group name\n"
      "• <code>{RULES}</code> = group regulation"
  )
  await message.answer(
      guide_text,
      parse_mode="HTML",
      reply_markup=welcome_setup_keyboard(message.chat.id),
  )


@dp.callback_query(F.data.startswith("wel_rem_"))
async def cb_welcome_remove(call: types.CallbackQuery, state: FSMContext):
  chat_id = int(call.data.split("_")[2])
  if not await is_admin(chat_id, call.from_user.id):
    return await call.answer("Admin များသာ လုပ်ဆောင်နိုင်ပါသည်။", show_alert=True)
  await state.clear()
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "UPDATE groups SET welcome_msg = '' WHERE chat_id = ?", (chat_id,)
    )
    await db.commit()
  await safe_edit_message(call, "🗑️ <b>Welcome message</b> ကို ဖယ်ရှားပြီးပါပြီ။")


@dp.callback_query(F.data.startswith("wel_can_"))
async def cb_welcome_cancel(call: types.CallbackQuery, state: FSMContext):
  chat_id = int(call.data.split("_")[2])
  if not await is_admin(chat_id, call.from_user.id):
    return await call.answer("Admin များသာ လုပ်ဆောင်နိုင်ပါသည်။", show_alert=True)
  await state.clear()
  await safe_edit_message(call, "✖️ <b>Welcome setup</b> ကို ပယ်ဖျက်လိုက်ပါပြီ။")


@dp.message(WelcomeSetupState.waiting_for_welcome)
async def process_welcome_setup(message: types.Message, state: FSMContext):
  data = await state.get_data()
  target_chat_id = data.get("target_chat_id", message.chat.id)
  if not await is_admin(target_chat_id, message.from_user.id):
    return
  if message.text and message.text.strip().startswith("/"):
    return

  new_tpl = message.text or message.caption or ""
  if not new_tpl.strip():
    return await message.answer(
        "ကျေးဇူးပြု၍ Welcome စာသား ပို့ပေးပါ။ (ပယ်ဖျက်ရန် Cancel ခလုတ်နှိပ်ပါ)"
    )

  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "UPDATE groups SET welcome_msg = ? WHERE chat_id = ?",
        (new_tpl.strip(), target_chat_id),
    )
    await db.commit()
  await state.clear()
  await message.answer(
      "✦ <b>Welcome message</b> ကို အောင်မြင်စွာ သတ်မှတ်ပြီးပါပြီ။",
      parse_mode="HTML",
  )


@dp.message(Command("setleave"))
async def cmd_setleave(message: types.Message):
  if message.chat.type == "private":
    return await message.answer("ဒီ Command ကို Group ထဲမှာပဲ သုံးပါ။")
  if not await is_admin(message.chat.id, message.from_user.id):
    return await message.answer("⛔ Admin များသာ ပြင်ဆင်နိုင်ပါသည်။")
  val = message.text.split(maxsplit=1)
  if len(val) < 2:
    return await message.answer(
        "ဥပမာ: <code>/setleave {NAME} ထွက်သွားပါပြီ။</code>", parse_mode="HTML"
    )
  await save_group(message.chat)
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "UPDATE groups SET leave_msg = ? WHERE chat_id = ?",
        (val[1].strip(), message.chat.id),
    )
    await db.commit()
  await message.answer(
      "✦ <b>Leave Message</b> ကို အောင်မြင်စွာ ပြင်ဆင်ပြီးပါပြီ။", parse_mode="HTML"
  )


@dp.message(Command("setphoto"))
async def cmd_setphoto(message: types.Message):
  if message.chat.type == "private":
    return await message.answer("ဒီ Command ကို Group ထဲမှာပဲ သုံးပါ။")
  if not await is_admin(message.chat.id, message.from_user.id):
    return await message.answer("⛔ Admin များသာ ပြင်ဆင်နိုင်ပါသည်။")
  if not message.reply_to_message or not message.reply_to_message.photo:
    return await message.answer(
        "ပုံတစ်ပုံကို <b>Reply</b> လုပ်ပြီး <code>/setphoto</code> ရိုက်ပါ။",
        parse_mode="HTML",
    )
  file_id = message.reply_to_message.photo[-1].file_id
  await save_group(message.chat)
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "UPDATE groups SET welcome_photo = ? WHERE chat_id = ?",
        (file_id, message.chat.id),
    )
    await db.commit()
  await message.answer(
      "🖼️ <b>Welcome Banner Photo</b> ကို သိမ်းဆည်းပြီးပါပြီ။", parse_mode="HTML"
  )


@dp.message(Command("setrules"))
async def cmd_setrules(message: types.Message):
  if message.chat.type == "private":
    return
  if not await is_admin(message.chat.id, message.from_user.id):
    return
  val = message.text.split(maxsplit=1)
  if len(val) < 2:
    return await message.answer(
        "ဥပမာ: <code>/setrules Link မချရ၊ 18+ မတင်ရ</code>", parse_mode="HTML"
    )
  await save_group(message.chat)
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "UPDATE groups SET rules_text = ? WHERE chat_id = ?",
        (val[1].strip(), message.chat.id),
    )
    await db.commit()
  await message.answer(
      "📜 <b>Group Rules</b> ကို သိမ်းဆည်းပြီးပါပြီ။", parse_mode="HTML"
  )


@dp.message(Command("rules"))
async def cmd_rules(message: types.Message):
  if message.chat.type == "private":
    return
  grp = await get_group(message.chat.id)
  rules = (
      grp["rules_text"]
      if grp and grp.get("rules_text")
      else "စည်းကမ်း မသတ်မှတ်ရသေးပါ။"
  )
  await message.answer(
      f"📜 <b>GROUP RULES</b>\n━━━━━━━━━━━━━━━━━━━━\n{rules}", parse_mode="HTML"
  )


@dp.message(Command("captcha"))
async def cmd_captcha(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  parts = message.text.split()
  if len(parts) < 2 or parts[1].lower() not in ["on", "off"]:
    return await message.answer(
        "သုံးပုံ: <code>/captcha on</code> သို့မဟုတ် <code>/captcha off</code>",
        parse_mode="HTML",
    )
  state_val = 1 if parts[1].lower() == "on" else 0
  await save_group(message.chat)
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "UPDATE groups SET captcha_enabled = ? WHERE chat_id = ?",
        (state_val, message.chat.id),
    )
    await db.commit()
  await message.answer(
      f"🛡️ CAPTCHA Shield: <b>{'ACTIVE' if state_val else 'OFF'}</b>",
      parse_mode="HTML",
  )


@dp.message(Command("antiforward"))
async def cmd_antiforward(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  parts = message.text.split()
  if len(parts) < 2 or parts[1].lower() not in ["on", "off"]:
    return await message.answer(
        "သုံးပုံ: <code>/antiforward on</code> သို့မဟုတ် <code>/antiforward"
        " off</code>",
        parse_mode="HTML",
    )
  state_val = 1 if parts[1].lower() == "on" else 0
  await save_group(message.chat)
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "UPDATE groups SET anti_forward = ? WHERE chat_id = ?",
        (state_val, message.chat.id),
    )
    await db.commit()
  await message.answer(
      f"↪️ Anti-Forward Shield: <b>{'ACTIVE' if state_val else 'OFF'}</b>",
      parse_mode="HTML",
  )


@dp.message(Command("nightmode"))
async def cmd_nightmode(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  parts = message.text.split()
  if len(parts) < 2 or parts[1].lower() not in ["on", "off"]:
    return await message.answer(
        "သုံးပုံ: <code>/nightmode on</code> သို့မဟုတ် <code>/nightmode off</code>"
        " (ည ၁၂:၀၀ - မနက် ၆:၀၀)",
        parse_mode="HTML",
    )
  state_val = 1 if parts[1].lower() == "on" else 0
  await save_group(message.chat)
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "UPDATE groups SET night_mode = ? WHERE chat_id = ?",
        (state_val, message.chat.id),
    )
    await db.commit()
  await message.answer(
      f"🌙 Night Mode Shield: <b>{'ACTIVE' if state_val else 'OFF'}</b>",
      parse_mode="HTML",
  )


@dp.message(Command("filter"))
async def cmd_filter(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  body = message.text.replace("/filter", "", 1).strip()
  if "|" not in body:
    return await message.answer(
        "ဥပမာ: <code>/filter စျေးနှုန်း | 1000 Kyat ပါခင်ဗျာ</code>",
        parse_mode="HTML",
    )
  kw, rep = [x.strip() for x in body.split("|", 1)]
  if not kw or not rep:
    return await message.answer("စကားလုံးနဲ့ မြန်မာအဖြေ နှစ်ခုလုံး ထည့်ပါ။")
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "INSERT OR REPLACE INTO filters (chat_id, keyword, reply_text) VALUES"
        " (?, ?, ?)",
        (message.chat.id, kw.lower(), rep),
    )
    await db.commit()
  await message.answer(
      f"✦ မြန်မာ Filter <code>{html.escape(kw)}</code> ကို ထည့်ပြီးပါပြီ။",
      parse_mode="HTML",
  )


@dp.message(Command("stop"))
async def cmd_stop(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  parts = message.text.split(maxsplit=1)
  if len(parts) < 2:
    return await message.answer(
        "ဥပမာ: <code>/stop စျေးနှုန်း</code>", parse_mode="HTML"
    )
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "DELETE FROM filters WHERE chat_id = ? AND keyword = ?",
        (message.chat.id, parts[1].strip().lower()),
    )
    await db.commit()
  await message.answer("🗑️ Filter ကို ဖျက်လိုက်ပါပြီ။")


async def run_tag_all(message: types.Message, custom_msg: str = ""):
  if message.chat.type == "private":
    return await message.answer("ဒီ Command ကို Group ထဲမှာပဲ သုံးပါ။")
  if not await is_admin(message.chat.id, message.from_user.id):
    return await message.answer(
        "⛔ လူခေါ်စနစ်ကို <b>Group Admin များသာ</b> အသုံးပြုနိုင်ပါသည်။",
        parse_mode="HTML",
    )

  async with aiosqlite.connect(DB_PATH) as db:
    async with db.execute(
        "SELECT user_id, full_name FROM group_members WHERE chat_id = ? AND"
        " user_id != ?",
        (message.chat.id, bot.id),
    ) as cur:
      members = await cur.fetchall()

  if not members:
    return await message.answer("ခေါ်ရန် မှတ်တမ်းရှိ Member မရှိသေးပါ။")

  header = (
      f"📣 <b>{html.escape(custom_msg)}</b>\n━━━━━━━━━━━━━━━━━━━━\n"
      if custom_msg
      else "📣 <b>ADMIN SUMMON ALERT</b>\n━━━━━━━━━━━━━━━━━━━━\n"
  )
  batch_size = 5
  for i in range(0, len(members), batch_size):
    chunk = members[i : i + batch_size]
    mentions = " ".join([
        f"<a href='tg://user?id={uid}'>{html.escape(name or 'Member')}</a>"
        for uid, name in chunk
    ])
    await message.answer((header if i == 0 else "") + mentions, parse_mode="HTML")
    if i + batch_size < len(members):
      await asyncio.sleep(1.5)


@dp.message(Command("all", "tagall"))
async def cmd_all(message: types.Message):
  parts = message.text.split(maxsplit=1)
  extra = parts[1].strip() if len(parts) > 1 else ""
  asyncio.create_task(run_tag_all(message, extra))


@dp.message(Command("report"))
async def cmd_report(message: types.Message):
  if message.chat.type == "private":
    return
  if not message.reply_to_message or not message.reply_to_message.from_user:
    return await message.answer(
        "တိုင်ကြားလိုသော စာကို <b>Reply</b> လုပ်ပြီး <code>/report</code> ရိုက်ပါ။",
        parse_mode="HTML",
    )
  target = message.reply_to_message.from_user
  admins = await bot.get_chat_administrators(message.chat.id)
  adm_mentions = " ".join([
      f"<a href='tg://user?id={a.user.id}'>Admin</a>"
      for a in admins
      if not a.user.is_bot
  ])
  await message.answer(
      "🚨 <b>ADMIN ALERT REPORT</b>\n"
      "━━━━━━━━━━━━━━━━━━━━\n"
      f"• Reporter: <a href='tg://user?id={message.from_user.id}'>{html.escape(message.from_user.first_name)}</a>\n"
      f"• Target: <a href='tg://user?id={target.id}'>{html.escape(target.first_name)}</a>\n"
      f"{adm_mentions}",
      parse_mode="HTML",
  )


@dp.message(Command("warn"))
async def cmd_warn(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  if not message.reply_to_message or not message.reply_to_message.from_user:
    return await message.answer(
        "စာကို Reply လုပ်ပြီး <code>/warn</code> ရိုက်ပါ။", parse_mode="HTML"
    )
  target = message.reply_to_message.from_user
  if await is_admin(message.chat.id, target.id):
    return await message.answer("Admin ကို Warn ပေးလို့ မရပါ။")

  async with aiosqlite.connect(DB_PATH) as db:
    async with db.execute(
        "SELECT warn_count FROM warns WHERE chat_id = ? AND user_id = ?",
        (message.chat.id, target.id),
    ) as cur:
      row = await cur.fetchone()
    cnt = (row[0] if row else 0) + 1
    if cnt >= 3:
      await db.execute(
          "DELETE FROM warns WHERE chat_id = ? AND user_id = ?",
          (message.chat.id, target.id),
      )
      await db.commit()
      try:
        await bot.restrict_chat_member(
            message.chat.id,
            target.id,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=int(time.time() + 86400),
        )
      except Exception:
        pass
      await message.answer(
          f"⛔ <b>{html.escape(target.first_name)}</b> Warn <b>3/3</b>"
          " ပြည့်သဖြင့် ၂၄ နာရီ Mute လိုက်ပါပြီ။",
          parse_mode="HTML",
      )
    else:
      await db.execute(
          "INSERT OR REPLACE INTO warns (chat_id, user_id, warn_count) VALUES"
          " (?, ?, ?)",
          (message.chat.id, target.id, cnt),
      )
      await db.commit()
      await message.answer(
          f"⚠️ <b>{html.escape(target.first_name)}</b> ကို Warn ပေးလိုက်ပါပြီ"
          f" (<b>{cnt}/3</b>)။",
          parse_mode="HTML",
      )


@dp.message(Command("unwarn"))
async def cmd_unwarn(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  if not message.reply_to_message or not message.reply_to_message.from_user:
    return
  target = message.reply_to_message.from_user
  async with aiosqlite.connect(DB_PATH) as db:
    await db.execute(
        "DELETE FROM warns WHERE chat_id = ? AND user_id = ?",
        (message.chat.id, target.id),
    )
    await db.commit()
  await message.answer(
      f"✦ <b>{html.escape(target.first_name)}</b> ၏ Warn ကို ရှင်းလင်းပြီးပါပြီ။",
      parse_mode="HTML",
  )


@dp.message(Command("mute"))
async def cmd_mute(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  if not message.reply_to_message or not message.reply_to_message.from_user:
    return
  target = message.reply_to_message.from_user
  try:
    await bot.restrict_chat_member(
        message.chat.id,
        target.id,
        permissions=ChatPermissions(can_send_messages=False),
        until_date=int(time.time() + 3600),
    )
    await message.answer(
        f"🔇 <b>{html.escape(target.first_name)}</b> ကို ၁ နာရီ Mute လိုက်ပါပြီ။",
        parse_mode="HTML",
    )
  except Exception as e:
    await message.answer(f"Error: {e}")


@dp.message(Command("unmute"))
async def cmd_unmute(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  if not message.reply_to_message or not message.reply_to_message.from_user:
    return
  target = message.reply_to_message.from_user
  try:
    await bot.restrict_chat_member(
        message.chat.id,
        target.id,
        permissions=ChatPermissions(
            can_send_messages=True,
            can_send_media_messages=True,
            can_send_other_messages=True,
            can_add_web_page_previews=True,
        ),
    )
    await message.answer(
        f"🔊 <b>{html.escape(target.first_name)}</b> ကို Mute"
        " ပြန်ဖြုတ်ပေးလိုက်ပါပြီ။",
        parse_mode="HTML",
    )
  except Exception as e:
    await message.answer(f"Error: {e}")


@dp.message(Command("kick"))
async def cmd_kick(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  if not message.reply_to_message or not message.reply_to_message.from_user:
    return
  target = message.reply_to_message.from_user
  try:
    await bot.ban_chat_member(message.chat.id, target.id)
    await bot.unban_chat_member(message.chat.id, target.id)
    await message.answer(
        f"👢 <b>{html.escape(target.first_name)}</b> ကို Group ထဲမှ"
        " ထုတ်လိုက်ပါပြီ။",
        parse_mode="HTML",
    )
  except Exception as e:
    await message.answer(f"Error: {e}")


@dp.message(Command("ban"))
async def cmd_ban(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  if not message.reply_to_message or not message.reply_to_message.from_user:
    return
  target = message.reply_to_message.from_user
  try:
    await bot.ban_chat_member(message.chat.id, target.id)
    await message.answer(
        f"🔨 <b>{html.escape(target.first_name)}</b> ကို Group မှ Ban လိုက်ပါပြီ။",
        parse_mode="HTML",
    )
  except Exception as e:
    await message.answer(f"Error: {e}")


@dp.message(Command("unban"))
async def cmd_unban(message: types.Message):
  if message.chat.type == "private" or not await is_admin(
      message.chat.id, message.from_user.id
  ):
    return
  if not message.reply_to_message or not message.reply_to_message.from_user:
    return
  target = message.reply_to_message.from_user
  try:
    await bot.unban_chat_member(message.chat.id, target.id)
    await message.answer(
        f"✦ <b>{html.escape(target.first_name)}</b> ကို Unban လုပ်ပေးလိုက်ပါပြီ။",
        parse_mode="HTML",
    )
  except Exception as e:
    await message.answer(f"Error: {e}")


@dp.message(F.new_chat_members)
async def on_user_join(message: types.Message):
  for member in message.new_chat_members:
    if member.id == bot.id:
      try:
        link = await bot.export_chat_invite_link(message.chat.id)
      except Exception:
        link = "Invite Link မရရှိသေးပါ"
      await save_group(message.chat, link)
      await message.answer(
          f"💎 <b>{BRAND_NAME}</b> ကို Group ထဲ ထည့်ပေးသည့်အတွက်"
          " ကျေးဇူးတင်ပါသည်။\nအပြည့်အဝ အလုပ်လုပ်ရန် Bot ကို <b>Admin</b>"
          " ပေးထားပါ။",
          parse_mode="HTML",
      )
      continue

    asyncio.create_task(add_user(member, chat_id=message.chat.id))
    grp = await get_group(message.chat.id)
    welcome_tpl = (
        grp["welcome_msg"]
        if grp and grp.get("welcome_msg") is not None
        else "◈ <b>{NAME}</b> ကို ကြိုဆိုပါသည်။"
    )
    if not welcome_tpl:
      continue

    rules_txt = (
        grp["rules_text"]
        if grp and grp.get("rules_text")
        else "စည်းကမ်း မသတ်မှတ်ရသေးပါ။"
    )
    photo_id = (
        grp["welcome_photo"] if grp and grp.get("welcome_photo") else ""
    )
    msg_text = format_welcome_template(
        welcome_tpl, member, message.chat, rules_txt
    )

    if grp and grp.get("captcha_enabled"):
      try:
        await bot.restrict_chat_member(
            message.chat.id,
            member.id,
            permissions=ChatPermissions(can_send_messages=False),
        )
      except Exception:
        pass
      kb = InlineKeyboardMarkup(
          inline_keyboard=[[
              InlineKeyboardButton(
                  text="✦ လူသားဖြစ်ကြောင်း အတည်ပြုမည်",
                  callback_data=f"cap_{message.chat.id}_{member.id}",
              )
          ]]
      )
      await message.answer(
          f"{msg_text}\n\n🛡️ စာပို့ခွင့်ရရန် အောက်ပါခလုတ်ကို နှိပ်ပါ။",
          parse_mode="HTML",
          reply_markup=kb,
      )
    else:
      if photo_id:
        await message.answer_photo(
            photo=photo_id,
            caption=msg_text,
            parse_mode="HTML",
            reply_markup=welcome_keyboard(),
        )
      else:
        await message.answer(
            msg_text, parse_mode="HTML", reply_markup=welcome_keyboard()
        )


@dp.callback_query(F.data.startswith("cap_"))
async def cb_captcha_verify(call: types.CallbackQuery):
  _, chat_id_s, uid_s = call.data.split("_")
  chat_id, uid = int(chat_id_s), int(uid_s)
  if call.from_user.id != uid:
    return await call.answer(
        "ဒီခလုတ်က ဝင်လာသူအတွက်သာ ဖြစ်ပါသည်။", show_alert=True
    )
  try:
    await bot.restrict_chat_member(
        chat_id,
        uid,
        permissions=ChatPermissions(
            can_send_messages=True,
            can_send_media_messages=True,
            can_send_other_messages=True,
            can_add_web_page_previews=True,
        ),
    )
    await safe_edit_message(
        call,
        f"✦ <b>{html.escape(call.from_user.first_name)}</b> အတည်ပြုပြီးပါပြီ။"
        " စာပို့နိုင်ပါပြီ။",
    )
  except Exception:
    await call.answer("Permission စစ်ဆေးပါ။", show_alert=True)


@dp.message(F.left_chat_member)
async def on_user_leave(message: types.Message):
  grp = await get_group(message.chat.id)
  leave_tpl = (
      grp["leave_msg"]
      if grp and grp.get("leave_msg")
      else "◈ <b>{NAME}</b> ထွက်သွားပါပြီ။"
  )
  rules_txt = (
      grp["rules_text"]
      if grp and grp.get("rules_text")
      else "စည်းကမ်း မသတ်မှတ်ရသေးပါ။"
  )
  await message.answer(
      format_welcome_template(
          leave_tpl, message.left_chat_member, message.chat, rules_txt
      ),
      parse_mode="HTML",
  )


@dp.message(F.chat.type.in_({"group", "supergroup"}))
async def group_security_and_filters(message: types.Message):
  if not message.from_user:
    return
  asyncio.create_task(add_user(message.from_user, chat_id=message.chat.id))

  chat_id = message.chat.id
  user_id = message.from_user.id
  text_content = message.text or message.caption or ""
  safe_name = html.escape(message.from_user.first_name)

  if re.search(r"(^|\s)@all(\s|$)", text_content.strip(), re.IGNORECASE):
    extra = re.sub(
        r"(^|\s)@all(\s|$)", " ", text_content, flags=re.IGNORECASE
    ).strip()
    asyncio.create_task(run_tag_all(message, extra))
    return

  now = time.time()
  hist = [t for t in user_spam_tracker.get(user_id, []) if now - t < 3]
  hist.append(now)
  user_spam_tracker[user_id] = hist

  if text_content and not text_content.strip().startswith("/"):
    low_txt = text_content.strip().lower()
    if low_txt in {"စကားပြောမယ်", "ခဏရပ်မယ်"}:
      asyncio.create_task(_do_vc_mute(chat_id, message))
      return
    if low_txt in {"ဆက်ဖွင့်မယ်", "ပြန်ဖွင့်မယ်"}:
      asyncio.create_task(_do_vc_unmute(chat_id, message))
      return

    async with aiosqlite.connect(DB_PATH) as db:
      async with db.execute(
          "SELECT keyword, reply_text FROM filters WHERE chat_id = ?",
          (chat_id,),
      ) as cur:
        rows = await cur.fetchall()
    for kw, rep in rows:
      if kw in low_txt:
        await message.reply(rep, parse_mode="HTML")
        return

    for key_mm, rep_mm in burmese_auto_replies.items():
      if low_txt == key_mm.lower() or re.search(
          rf"(^|\s){re.escape(key_mm.lower())}(\s|$)", low_txt
      ):
        await message.reply(rep_mm, parse_mode="HTML")
        return

  grp = await get_group(chat_id)
  if grp and grp.get("night_mode"):
    hour = datetime.now().hour
    if 0 <= hour < 6 and not await is_admin(chat_id, user_id):
      try:
        await message.delete()
      except Exception:
        pass
      return

  if await is_admin(chat_id, user_id):
    return

  if text_content:
    low_check = text_content.lower()
    async with aiosqlite.connect(DB_PATH) as db:
      async with db.execute(
          "SELECT phrase FROM spam_words WHERE chat_id = ?", (chat_id,)
      ) as cur:
        spam_rows = await cur.fetchall()
    if any(phrase and phrase in low_check for (phrase,) in spam_rows):
      try:
        await message.delete()
      except Exception:
        pass
      return await message.answer(
          f"🛡️ <b>{safe_name}</b> Spam စာသား ပါဝင်သဖြင့် ဖျက်ချလိုက်ပါပြီ။",
          parse_mode="HTML",
      )

  if len(hist) >= 4:
    try:
      await message.delete()
    except Exception:
      pass
    return await message.answer(
        f"⚠️ <b>{safe_name}</b> Spam စာများ ဖျက်ချလိုက်ပါပြီ။", parse_mode="HTML"
    )

  if grp and grp.get("anti_forward") and message.forward_origin:
    try:
      await message.delete()
    except Exception:
      pass
    return await message.answer(
        f"↪️ <b>{safe_name}</b> Forward စာများ ခွင့်မပြုပါ။", parse_mode="HTML"
    )

  if re.search(r"(https?://|t\.me/|www\.)", text_content, re.IGNORECASE):
    try:
      await message.delete()
      await bot.restrict_chat_member(
          chat_id,
          user_id,
          permissions=ChatPermissions(can_send_messages=False),
          until_date=int(now + 3600),
      )
    except Exception:
      pass
    return await message.answer(
        f"🚫 <b>{safe_name}</b> Link ချခွင့်မရှိပါ (၁ နာရီ Mute)။",
        parse_mode="HTML",
    )

  is_18 = any(w in text_content.lower() for w in bad_words_18)
  if message.sticker and message.sticker.set_name:
    if any(
        w in message.sticker.set_name.lower()
        for w in ["18", "nsfw", "sex", "porn", "hentai"]
    ):
      is_18 = True

  if is_18:
    try:
      await message.delete()
      await bot.restrict_chat_member(
          chat_id,
          user_id,
          permissions=ChatPermissions(can_send_messages=False),
          until_date=int(now + 86400),
      )
    except Exception:
      pass
    return await message.answer(
        f"🔞 <b>{safe_name}</b> 18+ အကြောင်းအရာ ဖျက်ချပြီး ၂၄ နာရီ Mute လိုက်ပါပြီ။",
        parse_mode="HTML",
    )

  if "@admin" in text_content.lower():
    admins = await bot.get_chat_administrators(chat_id)
    adm_text = " ".join([
        f"<a href='tg://user?id={a.user.id}'>Admin</a>"
        for a in admins
        if not a.user.is_bot
    ])
    await message.reply(
        f"🔔 Admin များကို ခေါ်ထားပါသည်: {adm_text}", parse_mode="HTML"
    )


# ==========================================
# 👑 OWNER PANEL & COMMANDS
# ==========================================
@dp.message(Command("addprem"))
async def cmd_addprem(message: types.Message):
  if message.from_user.id != OWNER_ID:
    return
  parts = message.text.split()
  if len(parts) < 2:
    return await message.answer(
        "ဥပမာ: <code>/addprem -1001234567890</code>", parse_mode="HTML"
    )
  try:
    cid = int(parts[1])
    async with aiosqlite.connect(DB_PATH) as db:
      await db.execute(
          "UPDATE groups SET is_premium = 1 WHERE chat_id = ?", (cid,)
      )
      await db.commit()
    await message.answer(
        f"💎 Group <code>{cid}</code> ကို Premium ဖွင့်ပေးလိုက်ပါပြီ။",
        parse_mode="HTML",
    )
  except Exception as e:
    await message.answer(f"Error: {e}")


@dp.message(Command("delprem"))
async def cmd_delprem(message: types.Message):
  if message.from_user.id != OWNER_ID:
    return
  parts = message.text.split()
  if len(parts) < 2:
    return await message.answer(
        "ဥပမာ: <code>/delprem -1001234567890</code>", parse_mode="HTML"
    )
  try:
    cid = int(parts[1])
    async with aiosqlite.connect(DB_PATH) as db:
      await db.execute(
          "UPDATE groups SET is_premium = 0 WHERE chat_id = ?", (cid,)
      )
      await db.commit()
    await message.answer(
        f"✦ Group <code>{cid}</code> ကို Free ပြန်ပြောင်းလိုက်ပါပြီ။",
        parse_mode="HTML",
    )
  except Exception as e:
    await message.answer(f"Error: {e}")


@dp.callback_query(F.data == "stats")
async def cb_stats(call: types.CallbackQuery):
  if call.from_user.id != OWNER_ID:
    return
  async with aiosqlite.connect(DB_PATH) as db:
    async with db.execute("SELECT COUNT(*) FROM users") as c:
      u_count = (await c.fetchone())[0]
    async with db.execute(
        "SELECT chat_id, title, invite_link, is_premium FROM groups"
    ) as c:
      gps = await c.fetchall()

  msg = (
      f"📊 <b>{BRAND_NAME} — STATS</b>\n━━━━━━━━━━━━━━━━━━━━\n👥 Total Users:"
      f" <code>{u_count}</code>\n🏢 Managed GPs: <code>{len(gps)}</code>\n\n"
  )
  for i, (cid, title, link, prem) in enumerate(gps, 1):
    badge = "💎" if prem else "🆓"
    msg += (
        f"{i}. {badge} <b>{html.escape(title or 'Group')}</b>\n   ID:"
        f" <code>{cid}</code>\n   🔗 {link}\n"
    )

  await safe_edit_message(
      call, msg, reply_markup=owner_keyboard(), disable_web_page_preview=True
  )


@dp.callback_query(F.data == "prem_manage")
async def cb_prem_manage(call: types.CallbackQuery):
  if call.from_user.id != OWNER_ID:
    return
  async with aiosqlite.connect(DB_PATH) as db:
    async with db.execute(
        "SELECT chat_id, title, is_premium FROM groups"
    ) as c:
      gps = await c.fetchall()

  if not gps:
    return await safe_edit_message(
        call,
        "GP မရှိသေးပါ။ Bot ကို GP ထဲထည့်ပြီး Admin ပေးပါ။",
        reply_markup=owner_keyboard(),
    )

  rows = []
  for cid, title, prem in gps:
    status = "💎 VIP" if prem else "🆓 FREE"
    rows.append([
        InlineKeyboardButton(
            text=f"{status} • {(title or 'Group')[:22]}",
            callback_data=f"toggleprem_{cid}",
        )
    ])
  rows.append([
      InlineKeyboardButton(
          text="⬅️ Back to Owner Panel", callback_data="back_owner"
      )
  ])

  await safe_edit_message(
      call,
      "💎 <b>PREMIUM GROUP MANAGER</b>",
      reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
  )


@dp.callback_query(F.data.startswith("toggleprem_"))
async def cb_toggle_prem(call: types.CallbackQuery):
  if call.from_user.id != OWNER_ID:
    return
  cid = int(call.data.split("_")[1])
  async with aiosqlite.connect(DB_PATH) as db:
    async with db.execute(
        "SELECT is_premium FROM groups WHERE chat_id = ?", (cid,)
    ) as cur:
      row = await cur.fetchone()
    new_val = 0 if (row and row[0]) else 1
    await db.execute(
        "UPDATE groups SET is_premium = ? WHERE chat_id = ?", (new_val, cid)
    )
    await db.commit()
  await call.answer(
      f"💎 Premium {'VIP ON' if new_val else 'FREE OFF'}", show_alert=True
  )
  await cb_prem_manage(call)


@dp.callback_query(F.data == "back_owner")
async def cb_back_owner(call: types.CallbackQuery):
  if call.from_user.id != OWNER_ID:
    return
  await safe_edit_message(
      call,
      f"👑 <b>{BRAND_NAME} — OWNER PANEL</b>",
      reply_markup=owner_keyboard(),
  )


@dp.callback_query(F.data == "lock_all")
async def cb_lock_all(call: types.CallbackQuery):
  if call.from_user.id != OWNER_ID:
    return
  async with aiosqlite.connect(DB_PATH) as db:
    async with db.execute("SELECT chat_id FROM groups") as c:
      gps = await c.fetchall()
  locked = 0
  for (cid,) in gps:
    try:
      await bot.set_chat_permissions(
          cid, ChatPermissions(can_send_messages=False)
      )
      locked += 1
    except Exception:
      pass
  await call.answer(
      f"🔒 GP {locked} ခုကို Emergency Lock ချလိုက်ပါပြီ!", show_alert=True
  )


@dp.callback_query(F.data == "unlock_all")
async def cb_unlock_all(call: types.CallbackQuery):
  if call.from_user.id != OWNER_ID:
    return
  async with aiosqlite.connect(DB_PATH) as db:
    async with db.execute("SELECT chat_id FROM groups") as c:
      gps = await c.fetchall()
  unlocked = 0
  for (cid,) in gps:
    try:
      await bot.set_chat_permissions(
          cid,
          ChatPermissions(
              can_send_messages=True,
              can_send_media_messages=True,
              can_send_other_messages=True,
              can_add_web_page_previews=True,
          ),
      )
      unlocked += 1
    except Exception:
      pass
  await call.answer(
      f"🔓 GP {unlocked} ခုကို ပြန်ဖွင့်လိုက်ပါပြီ!", show_alert=True
  )


@dp.callback_query(F.data == "broadcast")
async def cb_broadcast(call: types.CallbackQuery, state: FSMContext):
  if call.from_user.id != OWNER_ID:
    return
  await state.set_state(BroadcastState.waiting_for_content)
  await call.message.answer(
      "📢 GP အားလုံးဆီ ပို့မယ့် <b>စာ၊ ပုံ (သို့) Forward</b> ကို အခုပို့ပါ။"
      " (ပယ်ဖျက်ရန် /cancel)",
      parse_mode="HTML",
  )


@dp.message(Command("cancel"))
async def cmd_cancel(message: types.Message, state: FSMContext):
  await state.clear()
  await message.answer("✖️ လုပ်ဆောင်ချက်ကို ပယ်ဖျက်လိုက်ပါပြီ။")


@dp.message(BroadcastState.waiting_for_content)
async def process_broadcast(message: types.Message, state: FSMContext):
  if message.from_user.id != OWNER_ID:
    return
  await state.clear()
  async with aiosqlite.connect(DB_PATH) as db:
    async with db.execute("SELECT chat_id FROM groups") as c:
      gps = await c.fetchall()
  ok = 0
  for (cid,) in gps:
    try:
      await message.copy_to(chat_id=cid)
      ok += 1
    except Exception:
      pass
  await message.answer(
      f"✦ GP <code>{ok}</code> ခုဆီ Broadcast ပို့ပြီးပါပြီ။", parse_mode="HTML"
  )


# ==========================================
# 🚀 START BOT + VC + FLASK
# ==========================================
async def main():
  logging.basicConfig(level=logging.INFO)
  await init_db()
  threading.Thread(target=run_flask, daemon=True).start()
  asyncio.create_task(ensure_vc_ready())
  print(f"{BRAND_NAME} is running...")
  await bot.delete_webhook(drop_pending_updates=True)
  await dp.start_polling(bot)


if __name__ == "__main__":
  asyncio.run(main())
