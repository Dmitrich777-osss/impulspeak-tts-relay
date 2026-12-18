import asyncio
import os
from fastapi import FastAPI, Response, Header, HTTPException
from pydantic import BaseModel
import edge_tts

app = FastAPI()

RELAY_SECRET = os.environ.get("RELAY_SECRET", "")
ATTEMPTS = 3   # Microsoft иногда отвечает «звук не получен» на обычную фразу; повтор через полсекунды обычно проходит


class TTSRequest(BaseModel):
    text: str
    voice: str = "ru-RU-SvetlanaNeural"
    rate: str = "+0%"


@app.get("/")
async def health():
    return {"status": "ok"}


async def synthesize(req: TTSRequest) -> bytes:
    communicate = edge_tts.Communicate(req.text, req.voice, rate=req.rate)
    audio = b""
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio += chunk["data"]
    return audio


@app.post("/tts")
async def tts(req: TTSRequest, x_api_key: str = Header(default="")):
    if not RELAY_SECRET or x_api_key != RELAY_SECRET:
        raise HTTPException(status_code=401, detail="Unauthorized")
    last = "пустой ответ"
    for attempt in range(ATTEMPTS):
        try:
            audio = await synthesize(req)
            if audio:
                return Response(content=audio, media_type="audio/mpeg")
        except Exception as e:
            last = f"{type(e).__name__}: {str(e)[:200]}"
        print(f"TTS попытка {attempt + 1}/{ATTEMPTS} не удалась: {last}", flush=True)
        await asyncio.sleep(0.5)
    raise HTTPException(status_code=502, detail=f"edge-tts: {last}")
