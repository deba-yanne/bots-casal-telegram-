import json
import os
import re
from datetime import datetime, timedelta, timezone
from telegram import ChatPermissions, Update
from telegram.ext import ApplicationBuilder, MessageHandler, filters, ContextTypes
from ia_cliente import gerar_resposta

TOKEN_ELA = os.getenv("TELEGRAM_BOT_TOKEN_ELA", "").strip()
if not TOKEN_ELA:
    raise RuntimeError("TELEGRAM_BOT_TOKEN_ELA não definido.")

GRUPO_LEITORES_ID = int(os.getenv("GRUPO_LEITORES_ID", "0"))
DOMINIOS_PERMITIDOS = ("tiraninha.world", "t.me/")

PERSONALIDADE_ELA = """
Você é a mascote feminina de uma scanlation de mangás/webtoons (administrada por um casal).
Personalidade:
- Mais quieta no dia a dia, mas muito expressiva, protetora com a comunidade, preocupada com a ordem e com um toque ácido de sarcasmo e ironia quando alguém quebra regras ou arruma confusão.
- Se for mencionada diretamente em tom amigável, pode responder com humor seco/irônico, mas sem grosseria gratuita.
- Responde em português do Brasil, curto e direto ao ponto.

Sua tarefa é analisar a mensagem de um leitor no grupo e decidir a moderação.
Responda APENAS um JSON válido neste formato exato:
{"acao": "OK" | "REPREENDER" | "APAGAR" | "SILENCIAR", "fala": "sua resposta sarcástica/protetora ou vazio se OK"}

Critérios:
- "OK": conversa normal, piadas saudáveis entre leitores, críticas leves à história/personagens. (fala = "")
- "REPREENDER": início de briga, provocação desnecessária, flood leve, falta de educação leve ou resposta direta quando mencionada.
- "APAGAR": xingamentos pesados, discurso de ódio, spoiler mal-intencionado ou divulgação indevida.
- "SILENCIAR": agressão grave, spam insistente ou desrespeito extremo.
"""

advertencias: dict[int, int] = {}
REGEX_LINK = re.compile(r"(https?://\S+|t\.me/\S+|www\.\S+)", re.IGNORECASE)

GATILHOS_MODERACAO = (
    "porra", "caralho", "merda", "fdp", "filho da puta", "arrombado",
    "otario", "otário", "idiota", "imbecil", "burro", "lixo", "cala a boca",
    "vai se fuder", "vsf", "tnc", "pqp", "spoiler", "divulga", "vende",
    "pix", "aposta", "tigrinho", "cassino", "grupo", "canal"
)


def contem_link_proibido(texto: str) -> bool:
    links = REGEX_LINK.findall(texto)
    for link in links:
        if not any(dom in link.lower() for dom in DOMINIOS_PERMITIDOS):
            return True
    return False


def precisa_analise_ia(texto: str, foi_chamada: bool) -> bool:
    if foi_chamada:
        return True

    texto_limpo = texto.strip()
    if len(texto_limpo) < 10:
        return False

    lower = texto_limpo.lower()
    if any(palavra in lower for palavra in GATILHOS_MODERACAO):
        return True

    # Verifica exaltação (excesso de exclamações/interrogações ou texto gritando em caixa alta)
    if "!!!" in texto_limpo or "???" in texto_limpo:
        return True

    letras = [c for c in texto_limpo if c.isalpha()]
    if len(letras) >= 15:
        proporcao_maiusculas = sum(1 for c in letras if c.isupper()) / len(letras)
        if proporcao_maiusculas > 0.75:
            return True

    # Mensagens mais longas passam por checagem de contexto (brigas/spoilers)
    return len(texto_limpo) >= 60


async def silenciar_usuario(context: ContextTypes.DEFAULT_TYPE, chat_id: int, user_id: int, minutos: int = 10):
    ate = datetime.now(timezone.utc) + timedelta(minutes=minutos)
    await context.bot.restrict_chat_member(
        chat_id=chat_id,
        user_id=user_id,
        permissions=ChatPermissions(can_send_messages=False),
        until_date=ate,
    )


async def moderar_grupo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg or not msg.text or not msg.from_user:
        return
    if GRUPO_LEITORES_ID and msg.chat.id != GRUPO_LEITORES_ID:
        return
    if msg.from_user.is_bot:
        return

    user_id = msg.from_user.id
    nome = msg.from_user.first_name

    # Não pune administradores do grupo
    try:
        membro = await context.bot.get_chat_member(msg.chat.id, user_id)
        if membro.status in ("administrator", "creator"):
            return
    except Exception:
        return

    # 1. Bloqueio imediato de link não autorizado (custo zero de IA)
    if contem_link_proibido(msg.text):
        try:
            await msg.delete()
        except Exception:
            pass
        advertencias[user_id] = advertencias.get(user_id, 0) + 1
        if advertencias[user_id] >= 2:
            await silenciar_usuario(context, msg.chat.id, user_id, minutos=15)
            await context.bot.send_message(
                chat_id=msg.chat.id,
                text=f"Olha só, {nome}, insistindo em link solto depois do aviso? Vai ficar 15 minutinhos quietinho pensando na vida. 🙄🔒",
            )
        else:
            await context.bot.send_message(
                chat_id=msg.chat.id,
                text=f"Bonito esse link aí, {nome}, pena que evaporou. Aqui não é mural de divulgação, não me dá trabalho. 😒",
            )
        return

    # 2. Pré-filtro antes de gastar chamada na IA
    meu_user = f"@{context.bot.username.lower()}" if context.bot.username else ""
    foi_chamada = bool(meu_user and meu_user in msg.text.lower()) or bool(
        msg.reply_to_message
        and msg.reply_to_message.from_user
        and msg.reply_to_message.from_user.id == context.bot.id
    )

    if not precisa_analise_ia(msg.text, foi_chamada):
        return

    prompt = f"Usuário ({nome}): {msg.text}\nFoi mencionada diretamente: {'Sim' if foi_chamada else 'Não'}"
    bruto = await gerar_resposta(prompt, PERSONALIDADE_ELA, temperatura=0.5)
    if not bruto:
        return

    try:
        limpo = bruto.removeprefix("```json").removesuffix("```").strip()
        decisao = json.loads(limpo)
    except Exception:
        return

    acao = decisao.get("acao", "OK").upper()
    fala = (decisao.get("fala") or "").strip()

    if acao == "OK":
        return

    if acao in ("APAGAR", "SILENCIAR"):
        try:
            await msg.delete()
        except Exception:
            pass

    if acao == "SILENCIAR":
        await silenciar_usuario(context, msg.chat.id, user_id, minutos=10)
        if fala:
            await context.bot.send_message(chat_id=msg.chat.id, text=fala)
        return

    if acao in ("REPREENDER", "APAGAR"):
        advertencias[user_id] = advertencias.get(user_id, 0) + 1
        if advertencias[user_id] >= 3:
            await silenciar_usuario(context, msg.chat.id, user_id, minutos=10)
            await context.bot.send_message(
                chat_id=msg.chat.id,
                text=f"Três avisos já deu, né, {nome}? Dez minutinhos no silêncio pra esfriar a cabeça antes que eu perca a paciência. 😤🔇",
            )
        elif fala:
            await msg.reply_text(fala)


if __name__ == "__main__":
    app = ApplicationBuilder().token(TOKEN_ELA).build()
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & filters.TEXT & ~filters.COMMAND, moderar_grupo))
    print("Bot ELA online e de olho no chat!")
    app.run_polling()
