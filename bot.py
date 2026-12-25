import asyncio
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
from aiogram.filters import Command
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from flask import Flask
import yt_dlp

# ==========================================
# ⚙️ CONFIGURATION
# ==========================================
BOT_TOKEN = os.environ.get(
    "BOT_TOKEN", "9006198256:AAGEKPxHpesX3Q23CdJ-wToap3bqUYcHiSk"
).strip()
if not BOT_TOKEN:
  raise RuntimeError("BOT_TOKEN is missing")

OWNER_ID = int(os.environ.get("OWNER_ID", "8798123736"))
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

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())

vc_app = None
vc_calls = None
VC_READY = False
VC_LAST_ERROR = ""
_vc_lock = asyncio.Lock()

chat_queues: dict[int, list[dict]] = {}
active_playback: dict[int, dict] = {}
_auto_next_tasks: dict[int, asyncio.Task] = {}

# ==========================================
# 🌐 KEEP-ALIVE SERVER
# ==========================================
app = Flask(__name__)


@app.route("/")
def home():
  return "ONLINE"


def run_flask():
  port = int(os.environ.get("PORT", 8080))
  app.run(host="0.0.0.0", port=port)


# ==========================================
# 🎵 VC PLAYER FUNCTIONS
# ==========================================
def player_keyboard(chat_id: int):
  return InlineKeyboardMarkup(
      inline_keyboard=[[
          InlineKeyboardButton(
              text="⏭️ Skip", callback_data=f"vc_skip_{chat_id}"
          ),
          InlineKeyboardButton(
              text="⏹️ Stop", callback_data=f"vc_stop_{chat_id}"
          ),
      ]]
  )


def _cancel_auto_next(chat_id: int):
  t = _auto_next_tasks.pop(chat_id, None)
  if t and not t.done():
    t.cancel()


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
        "Invalid or truncated VC_SESSION_STRING"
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
          name="vc_userbot",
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
      logging.info(f"VC ready: {me.first_name} ({me.id})")
      return True
    except Exception as e:
      VC_READY = False
      VC_LAST_ERROR = repr(e)
      logging.error(f"VC error: {e!r}")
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
    logging.warning(f"Join group warning ({chat_id}): {e}")


def _extract_stream_sync(query: str):
  ydl_opts = {
      "noplaylist": True,
      "quiet": True,
      "no_warnings": True,
      "nocolor": True,
      "default_search": "ytsearch1",
      "format": "bestaudio[ext=m4a]/bestaudio/best",
      "socket_timeout": 12,
      "retries": 2,
      "skip_download": True,
      "geo_bypass": True,
      "extractor_args": {
          "youtube": {
              "player_client": ["android", "web"],
          }
      },
  }
  if YT_PROXY:
    ydl_opts["proxy"] = YT_PROXY

  with yt_dlp.YoutubeDL(ydl_opts) as ydl:
    info = ydl.extract_info(query, download=False)
    if "entries" in info and info["entries"]:
      info = info["entries"][0]
    title = info.get("title") or query
    duration = int(info.get("duration") or 0)
    stream_url = info.get("url")
    if not stream_url:
      raise RuntimeError("Stream URL မရရှိပါ။")
    return {
        "stream_url": stream_url,
        "title": title,
        "duration": duration,
    }


async def _join_and_play_vc(chat_id: int, stream_url: str):
  if vc_calls is None or vc_app is None:
    raise RuntimeError(f"VC client not ready: {VC_LAST_ERROR}")
  try:
    await asyncio.wait_for(_ensure_vc_in_group(chat_id), timeout=4.0)
  except Exception:
    pass

  from pytgcalls.types import MediaStream

  ff_args = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
  try:
    from pytgcalls.types import AudioQuality

    stream = MediaStream(
        stream_url,
        audio_parameters=AudioQuality.HIGH,
        video_flags=MediaStream.Flags.IGNORE,
        ffmpeg_parameters=ff_args,
    )
  except Exception:
    stream = MediaStream(stream_url)

  await asyncio.wait_for(vc_calls.play(chat_id, stream), timeout=15.0)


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


async def _auto_next_worker(
    chat_id: int, reply_msg: types.Message, wait_sec: int, token: float
):
  try:
    await asyncio.sleep(max(1, int(wait_sec)))
    cur = active_playback.get(chat_id)
    if not cur or cur.get("token") != token:
      return
    active_playback.pop(chat_id, None)
    q = chat_queues.get(chat_id, [])
    if q:
      nxt = q.pop(0)
      await _start_play(chat_id, reply_msg, nxt["query"], nxt["requester"])
  except asyncio.CancelledError:
    pass
  except Exception as e:
    logging.warning(f"Auto-next warning: {e}")


async def _start_play(
    chat_id: int,
    reply_msg: types.Message,
    query: str,
    requester: str,
    from_skip: bool = False,
):
  if not from_skip and active_playback.get(chat_id, {}).get("playing"):
    q = chat_queues.setdefault(chat_id, [])
    q.append({"query": query, "requester": requester})
    await reply_msg.answer(
        f"➕ Queue #{len(q)}: <b>{html.escape(query)}</b>",
        parse_mode="HTML",
        reply_markup=player_keyboard(chat_id),
    )
    return

  _cancel_auto_next(chat_id)
  token = time.time()
  active_playback[chat_id] = {"playing": True, "query": query, "token": token}
  status_msg = await reply_msg.answer(
      f"🎵 <b>{html.escape(query)}</b> ကို VC ထဲ ဖွင့်နေပါသည်...",
      parse_mode="HTML",
  )

  try:
    vc_ok = await ensure_vc_ready()
    if not vc_ok:
      active_playback.pop(chat_id, None)
      await status_msg.edit_text(
          f"❌ VC ချိတ်ဆက်မရပါ: <code>{html.escape(VC_LAST_ERROR[:180])}</code>",
          parse_mode="HTML",
      )
      return

    loop = asyncio.get_running_loop()
    data = await asyncio.wait_for(
        loop.run_in_executor(None, _extract_stream_sync, query),
        timeout=18.0,
    )
    title = data["title"]
    duration = data["duration"]
    stream_url = data["stream_url"]

    await _join_and_play_vc(chat_id, stream_url)

    dur_str = (
        f"{duration // 60}:{duration % 60:02d}" if duration > 0 else "N/A"
    )
    await status_msg.edit_text(
        f"🎶 <b>VC မှာ ဖွင့်နေပါပြီ</b>\n"
        f"• Title: <b>{html.escape(title)}</b>\n"
        f"• Duration: <code>{dur_str}</code>\n"
        f"• By: {html.escape(requester)}",
        parse_mode="HTML",
        reply_markup=player_keyboard(chat_id),
    )

    if duration > 0:
      _auto_next_tasks[chat_id] = asyncio.create_task(
          _auto_next_worker(chat_id, reply_msg, duration, token)
      )
  except asyncio.TimeoutError:
    active_playback.pop(chat_id, None)
    await status_msg.edit_text(
        "⏱️ ရှာဖွေချိန် ကြာသွားပါသည်။ သီချင်းနာမည် ထပ်ရိုက်ကြည့်ပါ။",
        parse_mode="HTML",
    )
  except Exception as e:
    active_playback.pop(chat_id, None)
    clean_err = re.sub(r"\x1b\[[0-9;]*m", "", str(e))
    await status_msg.edit_text(
        f"❌ <b>ဖွင့်မရပါ:</b> <code>{html.escape(clean_err[:180])}</code>",
        parse_mode="HTML",
    )


async def _do_skip(chat_id: int, target_msg: types.Message):
  _cancel_auto_next(chat_id)
  active_playback.pop(chat_id, None)
  await _stop_vc_call(chat_id)
  q = chat_queues.get(chat_id, [])
  if q:
    nxt = q.pop(0)
    await _start_play(
        chat_id, target_msg, nxt["query"], nxt["requester"], from_skip=True
    )
  else:
    await target_msg.answer("⏭️ Skip လုပ်ပြီးပါပြီ။ Queue ထဲ မရှိတော့ပါ။")


async def _do_stop(chat_id: int, target_msg: types.Message):
  _cancel_auto_next(chat_id)
  active_playback.pop(chat_id, None)
  chat_queues[chat_id] = []
  await _stop_vc_call(chat_id)
  await target_msg.answer("⏹️ VC မှ ရပ်လိုက်ပါပြီ။")


# ==========================================
# 📌 COMMANDS
# ==========================================
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
  await message.answer(
      "🎵 VC ထဲ သီချင်းဖွင့်ရန် <code>/play သီချင်းနာမည်</code> ရိုက်ပါ။",
      parse_mode="HTML",
  )


@dp.message(Command("play", "song"))
async def cmd_play(message: types.Message):
  parts = (message.text or "").split(maxsplit=1)
  if len(parts) < 2 or not parts[1].strip():
    return await message.answer(
        "သုံးပုံ: <code>/play သီချင်းနာမည်</code>", parse_mode="HTML"
    )
  req_name = (
      message.from_user.full_name or message.from_user.first_name or "User"
  )
  asyncio.create_task(
      _start_play(message.chat.id, message, parts[1].strip(), req_name)
  )


@dp.message(Command("skip"))
async def cmd_skip(message: types.Message):
  asyncio.create_task(_do_skip(message.chat.id, message))


@dp.message(Command("stop", "vstop"))
async def cmd_stop(message: types.Message):
  asyncio.create_task(_do_stop(message.chat.id, message))


@dp.callback_query(F.data.startswith("vc_skip_"))
async def cb_skip(call: types.CallbackQuery):
  chat_id = int(call.data.split("_")[2])
  await call.answer("⏭️ Skip...")
  asyncio.create_task(_do_skip(chat_id, call.message))


@dp.callback_query(F.data.startswith("vc_stop_"))
async def cb_stop(call: types.CallbackQuery):
  chat_id = int(call.data.split("_")[2])
  await call.answer("⏹️ Stop...")
  asyncio.create_task(_do_stop(chat_id, call.message))


@dp.message(Command("vcstatus"))
async def cmd_vcstatus(message: types.Message):
  ok = await ensure_vc_ready()
  me_info = "Not connected"
  if ok and vc_app is not None:
    me = await vc_app.get_me()
    me_info = f"{me.first_name} ({me.id})"
  await message.answer(
      f"🎙️ VC Status: <b>{'CONNECTED ✅' if ok else 'DISCONNECTED ❌'}</b>\n"
      f"Account: {html.escape(me_info)}\n"
      f"Last Error: <code>{html.escape(VC_LAST_ERROR or 'None')}</code>",
      parse_mode="HTML",
  )


async def main():
  logging.basicConfig(level=logging.INFO)
  threading.Thread(target=run_flask, daemon=True).start()
  asyncio.create_task(ensure_vc_ready())
  await bot.delete_webhook(drop_pending_updates=True)
  await dp.start_polling(bot)


if __name__ == "__main__":
  asyncio.run(main())
