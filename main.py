import logging
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from telegram import Update

from bot import criar_bot
from config import settings

# ── Logging ────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,  # Railway e outros PaaS lêem stdout para logs
)
logger = logging.getLogger(__name__)


# ── Lifespan ───────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Arranque
    from database import init_db
    init_db()  # cria tabelas se não existirem
    logger.info("Base de dados inicializada")

    webhook_endpoint = f"{settings.webhook_url}/webhook"
    await bot_app.bot.set_webhook(url=webhook_endpoint)
    logger.info("Webhook registado em: %s", webhook_endpoint)
    await bot_app.initialize()
    yield
    # Shutdown
    await bot_app.bot.delete_webhook()
    await bot_app.shutdown()
    logger.info("Bot terminado com sucesso")


bot_app = criar_bot()
api = FastAPI(title="FinanceBot", lifespan=lifespan)


# ── Endpoint de webhook ────────────────────────────────────────────────────────
@api.post("/webhook")
async def webhook(request: Request) -> Response:
    data = await request.json()
    update = Update.de_json(data, bot_app.bot)
    await bot_app.process_update(update)
    return Response(status_code=200)


@api.get("/health")
async def health() -> dict:
    """
    Endpoint de health check.
    Porquê? O Railway (e outros PaaS) fazem ping periódico a um endpoint
    para saber se o serviço está vivo. Sem isto, podem reiniciar o container
    desnecessariamente. Responde sempre 200 com status básico.
    """
    return {"status": "ok", "bot": "FinanceBot v1.0"}
