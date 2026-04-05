"""
bot.py — Lógica do Telegram 
"""

import logging
from datetime import date

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

from ai_parser import parse_mensagem, Transacao
from config import settings
import database as db
import sheets

logger = logging.getLogger(__name__)

pending: dict[int, Transacao] = {}


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "👋 Olá! Sou o teu assistente financeiro.\n\n"
        "Diz-me simplesmente o que gastaste ou recebeste:\n"
        "• _gastei 45€ no Pingo Doce_\n"
        "• _recebi salário 1200€_\n"
        "• _uber para o trabalho 12.50_\n\n"
        "Comandos:\n"
        "/resumo — ver totais do mês actual\n"
        "/desfazer — apagar a última entrada\n"
        "/ajuda — instruções",
        parse_mode="Markdown",
    )


async def ajuda(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "*Como usar:*\n\n"
        "Escreve em linguagem natural. Exemplos:\n"
        "• `almoço 8.50`\n"
        "• `gasolina 60 euros`\n"
        "• `cinema com a Ana 15€`\n"
        "• `freelance recebido 500`\n\n"
        "Cada mensagem é interpretada pelo AI e confirmada contigo antes de ser guardada.",
        parse_mode="Markdown",
    )


async def resumo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    hoje = date.today()
    dados = db.resumo_mensal(user_id, hoje.year, hoje.month)

    meses_pt = {
        1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril",
        5: "Maio", 6: "Junho", 7: "Julho", 8: "Agosto",
        9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro",
    }
    titulo = f"📊 *{meses_pt[hoje.month]} {hoje.year}*\n\n"

    total_despesas = sum(dados["despesas"].values())
    if dados["despesas"]:
        linhas_despesas = "*💸 Despesas:*\n"
        for categoria, valor in sorted(dados["despesas"].items(), key=lambda x: -x[1]):
            linhas_despesas += f"  {categoria}: `{valor:.2f}€`\n"
        linhas_despesas += f"  *Total: `{total_despesas:.2f}€`*\n\n"
    else:
        linhas_despesas = "*💸 Despesas:* nenhuma registada\n\n"

    total_rendimentos = sum(dados["rendimentos"].values())
    if dados["rendimentos"]:
        linhas_rendimentos = "*💰 Rendimentos:*\n"
        for categoria, valor in sorted(dados["rendimentos"].items(), key=lambda x: -x[1]):
            linhas_rendimentos += f"  {categoria}: `{valor:.2f}€`\n"
        linhas_rendimentos += f"  *Total: `{total_rendimentos:.2f}€`*\n\n"
    else:
        linhas_rendimentos = "*💰 Rendimentos:* nenhum registado\n\n"

    saldo = total_rendimentos - total_despesas
    emoji_saldo = "✅" if saldo >= 0 else "⚠️"
    linha_saldo = f"{emoji_saldo} *Saldo: `{saldo:+.2f}€`*"

    await update.message.reply_text(
        titulo + linhas_despesas + linhas_rendimentos + linha_saldo,
        parse_mode="Markdown",
    )


async def desfazer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    ultima = db.ultima_transacao(user_id)

    if ultima is None:
        await update.message.reply_text("Não encontrei nenhuma transação para apagar.")
        return

    teclado = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Sim, apagar", callback_data="desfazer_confirmar"),
            InlineKeyboardButton("❌ Cancelar", callback_data="desfazer_cancelar"),
        ]
    ])
    sinal = "-" if ultima.tipo == "despesa" else "+"
    await update.message.reply_text(
        f"Vais apagar:\n\n"
        f"*{ultima.descricao}* — `{sinal}{ultima.valor:.2f}€`\n"
        f"{ultima.categoria} · {ultima.data.strftime('%d/%m/%Y')}\n\n"
        f"Tens a certeza?",
        parse_mode="Markdown",
        reply_markup=teclado,
    )


async def processar_mensagem(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    texto = update.message.text

    await context.bot.send_chat_action(chat_id=update.effective_chat.id, action="typing")

    transacao = await parse_mensagem(texto)

    if transacao is None:
        await update.message.reply_text(
            "🤔 Não consegui perceber essa mensagem.\n\n"
            "Tenta algo como:\n"
            "• _gastei 20€ no supermercado_\n"
            "• _recebi 500 de freelance_",
            parse_mode="Markdown",
        )
        return

    pending[user_id] = transacao

    teclado = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Confirmar", callback_data="confirmar"),
            InlineKeyboardButton("❌ Cancelar", callback_data="cancelar"),
        ]
    ])

    await update.message.reply_text(
        f"Registei isto:\n\n{transacao.resumo()}\n\n_Está correcto?_",
        parse_mode="Markdown",
        reply_markup=teclado,
    )


async def callback_botoes(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    user_id = update.effective_user.id

    if query.data == "confirmar":
        transacao = pending.pop(user_id, None)
        if transacao is None:
            await query.edit_message_text("⚠️ Sessão expirada. Envia a mensagem novamente.")
            return

        entrada_db = db.guardar_transacao(
            user_id=user_id,
            tipo=transacao.tipo,
            valor=transacao.valor,
            categoria=transacao.categoria,
            descricao=transacao.descricao,
            data=transacao.data,
        )

        sucesso_sheets = sheets.adicionar_transacao(
            tipo=transacao.tipo,
            valor=transacao.valor,
            categoria=transacao.categoria,
            descricao=transacao.descricao,
            data_transacao=transacao.data,
        )

        if sucesso_sheets:
            db.marcar_sincronizado(entrada_db.id)

        nota_sheets = "" if sucesso_sheets else "\n\n⚠️ _Guardado localmente. Google Sheets temporariamente indisponível._"
        await query.edit_message_text(
            f"✅ *Guardado!*\n\n{transacao.resumo()}{nota_sheets}",
            parse_mode="Markdown",
        )

    elif query.data == "cancelar":
        pending.pop(user_id, None)
        await query.edit_message_text("🗑️ Cancelado. Nada foi guardado.")

    elif query.data == "desfazer_confirmar":
        ultima = db.ultima_transacao(user_id)
        if ultima is None:
            await query.edit_message_text("Nada para apagar.")
            return
        db.apagar_transacao(ultima.id)
        await query.edit_message_text(
            f"🗑️ *Apagado:* {ultima.descricao} — `{ultima.valor:.2f}€`",
            parse_mode="Markdown",
        )

    elif query.data == "desfazer_cancelar":
        await query.edit_message_text("Ok, mantive a entrada.")


def criar_bot() -> Application:
    app = Application.builder().token(settings.telegram_token).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("ajuda", ajuda))
    app.add_handler(CommandHandler("resumo", resumo))
    app.add_handler(CommandHandler("desfazer", desfazer))
    app.add_handler(CallbackQueryHandler(callback_botoes))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, processar_mensagem))

    return app
