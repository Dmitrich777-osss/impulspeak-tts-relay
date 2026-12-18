import asyncio
import os
from fastapi import FastAPI, Response, Header, HTTPException
from pydantic import BaseModel
import edge_tts

app = FastAPI()

RELAY_SECRET = os.environ.get("RELAY_SECRET", "")
# Microsoft иногда отвечает «звук не получен» (отказ за 3-6 с, успех за 1-5 с), особенно на английский текст русским голосом.
# Попытки запускаются ПО ОЧЕРЕДИ с интервалом, а не все разом (32 соединения на одну сцену Microsoft сам отбивает), и первая удавшаяся
# побеждает. Всего не дольше DEADLINE секунд: школа ждёт релей 10 с и дальше идёт на запасной голос.
MAX_ATTEMPTS = 4
STAGGER = 2.0         # через сколько секунд без успеха запускать следующую попытку
ATTEMPT_LIMIT = 5.0   # сколько ждать одну попытку
DEADLINE = 9.0
MAX_CONNECTIONS = 6   # одновременных соединений с Microsoft на весь релей
_slots = asyncio.Semaphore(MAX_CONNECTIONS)


class TTSRequest(BaseModel):
    text: str
    voice: str = "ru-RU-SvetlanaNeural"
    rate: str = "+0%"


@app.get("/")
async def health():
    return {"status": "ok"}


async def attempt(req: TTSRequest) -> bytes:
    audio = b""

    async def go():
        nonlocal audio
        async for chunk in edge_tts.Communicate(req.text, req.voice, rate=req.rate).stream():
            if chunk["type"] == "audio":
                audio += chunk["data"]

    async with _slots:
        await asyncio.wait_for(go(), ATTEMPT_LIMIT)
    if not audio:
        raise ValueError("пустой ответ")
    return audio


async def synthesize(req: TTSRequest):
    """(звук, число запущенных попыток). Первый удавшийся побеждает, остальные отменяются."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    pending, started = set(), 0
    try:
        while True:
            if started < MAX_ATTEMPTS:
                pending.add(asyncio.create_task(attempt(req)))
                started += 1
                wait = STAGGER
            else:
                wait = DEADLINE - (loop.time() - start)
            wait = min(wait, DEADLINE - (loop.time() - start))
            if not pending or wait <= 0:
                return b"", started
            done, pending = await asyncio.wait(pending, timeout=wait, return_when=asyncio.FIRST_COMPLETED)
            for d in done:
                if d.exception() is None:
                    return d.result(), started
            if started >= MAX_ATTEMPTS and not pending:
                return b"", started
    finally:
        for p in pending:
            p.cancel()


@app.post("/tts")
async def tts(req: TTSRequest, x_api_key: str = Header(default="")):
    if not RELAY_SECRET or x_api_key != RELAY_SECRET:
        raise HTTPException(status_code=401, detail="Unauthorized")
    audio, started = await synthesize(req)
    if not audio:
        print(f"TTS отказ после {started} попыток: {req.voice} {req.text[:40]!r}", flush=True)
        raise HTTPException(status_code=502, detail="edge-tts: звук не получен")
    return Response(content=audio, media_type="audio/mpeg")
