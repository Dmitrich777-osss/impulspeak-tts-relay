import asyncio
import os
from fastapi import FastAPI, Response, Header, HTTPException
from pydantic import BaseModel
import edge_tts

app = FastAPI()

RELAY_SECRET = os.environ.get("RELAY_SECRET", "")
# Microsoft сегодня часто отвечает «звук не получен» на английский текст русским голосом (отказ приходит за 3-6 с, успех за 1-5 с).
# Поэтому пробуем несколько раз ОДНОВРЕМЕННО и берём первый удавшийся: быстрее, чем по очереди. Всего не дольше ~9 с:
# школа ждёт ответа релея 10 с и дальше идёт на запасной голос.
ROUNDS = ((4, 5.0), (4, 3.5))   # (сколько попыток сразу, сколько секунд ждать каждую)


class TTSRequest(BaseModel):
    text: str
    voice: str = "ru-RU-SvetlanaNeural"
    rate: str = "+0%"


@app.get("/")
async def health():
    return {"status": "ok"}


async def attempt(req: TTSRequest, limit: float) -> bytes:
    audio = b""

    async def go():
        nonlocal audio
        async for chunk in edge_tts.Communicate(req.text, req.voice, rate=req.rate).stream():
            if chunk["type"] == "audio":
                audio += chunk["data"]

    await asyncio.wait_for(go(), limit)
    if not audio:
        raise ValueError("пустой ответ")
    return audio


async def synthesize(req: TTSRequest):
    """(звук, число запущенных попыток). Первый удавшийся побеждает, остальные отменяются."""
    started = 0
    for count, limit in ROUNDS:
        tasks = [asyncio.create_task(attempt(req, limit)) for _ in range(count)]
        started += count
        pending = set(tasks)
        try:
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for d in done:
                    if d.exception() is None:
                        return d.result(), started
        finally:
            for p in pending:
                p.cancel()
    return b"", started


@app.post("/tts")
async def tts(req: TTSRequest, x_api_key: str = Header(default="")):
    if not RELAY_SECRET or x_api_key != RELAY_SECRET:
        raise HTTPException(status_code=401, detail="Unauthorized")
    audio, started = await synthesize(req)
    if not audio:
        print(f"TTS отказ после {started} попыток: {req.voice} {req.text[:40]!r}", flush=True)
        raise HTTPException(status_code=502, detail="edge-tts: звук не получен")
    return Response(content=audio, media_type="audio/mpeg")
