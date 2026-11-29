import asyncio
import os
from google import genai
from google.genai import types

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
_cliente = genai.Client(api_key=GEMINI_API_KEY) if GEMINI_API_KEY else None


async def gerar_resposta(
    mensagem: str,
    system_instruction: str,
    temperatura: float = 0.8,
    modelo: str = "gemini-2.5-flash",
) -> str:
    if not _cliente:
        return ""

    def _executar():
        resp = _cliente.models.generate_content(
            model=modelo,
            contents=mensagem,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=temperatura,
            ),
        )
        return (resp.text or "").strip()

    return await asyncio.to_thread(_executar)
