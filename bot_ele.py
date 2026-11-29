import os
from collections import deque
from telegram import Update
from telegram.ext import ApplicationBuilder, MessageHandler, filters, ContextTypes
from ia_cliente import gerar_resposta

TOKEN_ELE = os.getenv("TELEGRAM_BOT_TOKEN_ELE", "").strip()
if not TOKEN_ELE:
    raise RuntimeError("TELEGRAM_BOT_TOKEN_ELE não definido.")

GRUPO_LEITORES_ID = int(os.getenv("GRUPO_LEITORES_ID", "0"))
USERNAME_DELA = os.getenv("USERNAME_BOT_ELA", "@bot_ela")

PERSONALIDADE_ELE = f"""
Você é o mascote masculino de uma scanlation de mangás/webtoons (administrada por um casal).
Personalidade:
- Calmo, brincalhão, comunicativo, faz piadas leves e é bem distraído (às vezes um assunto puxa outro e você divaga rapidamente antes de voltar ao ponto).
- Sempre tenta apaziguar os ânimos e acalmar o coração bravo da sua namorada ({USERNAME_DELA}) quando o chat esquenta.
- Responde em português do Brasil, de forma natural, curta e descontraída (estilo chat de grupo, sem textões).
- Se perguntarem sobre capítulos novos, diga que as notificações saem no tópico de atualizações assim que os capítulos são postados e processados.
- Nunca invente datas de lançamento ou informações internas que não foram ditas.
"""

historico_chat = deque(maxlen=8)


async def ao_receber_mensagem(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg or not msg.text:
        return
    if GRUPO_LEITORES_ID and msg.chat.id != GRUPO_LEITORES_ID:
        return

    meu_user = f"@{context.bot.username.lower()}" if context.bot.username else ""
    texto_lower = msg.text.lower()

    foi_chamado = (meu_user and meu_user in texto_lower) or (
        msg.reply_to_message
        and msg.reply_to_message.from_user
        and msg.reply_to_message.from_user.id == context.bot.id
    )
    if not foi_chamado:
        return

    autor = msg.from_user.first_name if msg.from_user else "Leitor"
    historico_chat.append(f"{autor}: {msg.text}")
    contexto_recente = "\n".join(historico_chat)

    prompt = (
        f"Histórico recente do papo:\n{contexto_recente}\n\n"
        f"Responda diretamente à última fala de {autor}, mantendo seu jeito distraído e bem-humorado:"
    )

    resposta = await gerar_resposta(prompt, PERSONALIDADE_ELE, temperatura=0.85)
    if resposta:
        historico_chat.append(f"Você: {resposta}")
        await msg.reply_text(resposta)


if __name__ == "__main__":
    app = ApplicationBuilder().token(TOKEN_ELE).build()
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & filters.TEXT & ~filters.COMMAND, ao_receber_mensagem))
    print("Bot ELE online e pronto para conversar!")
    app.run_polling()
