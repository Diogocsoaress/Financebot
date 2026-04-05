"""
sheets.py — Integração com Google Sheets via gspread

Porquê gspread e não a Google API Client Library oficial?
  - A biblioteca oficial do Google é verbosa e baixo nível: tens de construir
    pedidos JSON à mão, gerir paginação, etc.
  - O gspread é um wrapper de alto nível: `sheet.append_row([...])` e pronto.
  - Para o nosso caso de uso (append de linhas) o gspread é ideal.

Porquê Service Account e não OAuth do utilizador?
  - OAuth pede ao utilizador para fazer login numa janela do browser — impossível
    num bot de Telegram sem interface.
  - Uma Service Account é uma "conta de serviço" que o teu servidor usa
    autonomamente, com as permissões que tu definiste. Sem interacção humana.
  - A Service Account recebe acesso ao Sheets quando tu partilhas a spreadsheet
    com o email da service account (como farias com qualquer pessoa).
"""

import logging
from datetime import date

import gspread
from google.oauth2.service_account import Credentials

from config import settings

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

CABECALHOS = ["Data", "Tipo", "Categoria", "Descrição", "Valor (€)"]


def _get_client() -> gspread.Client:
    """
    Cria e devolve um cliente autenticado do gspread.

    Porquê uma função privada em vez de uma variável global?
    Se o token da service account expirar (dura 1h), um cliente global ficaria
    inválido para sempre. Ao criar o cliente a cada operação, garantimos que
    o token é sempre fresco. O overhead é mínimo — é apenas construir um objecto.
    """
    creds = Credentials.from_service_account_file(
        settings.google_credentials_file,
        scopes=SCOPES,
    )
    return gspread.authorize(creds)


def _get_ou_criar_aba(spreadsheet: gspread.Spreadsheet, nome_aba: str) -> gspread.Worksheet:
    """
    Devolve a aba com o nome indicado. Se não existir, cria-a com cabeçalhos.

    Porquê criar abas por mês automaticamente?
    Facilita muito a análise manual — cada mês é uma aba separada.
    Podes fazer pivot tables, gráficos, etc., por mês sem filtros.
    Além disso, sheets com muitas linhas ficam lentos; abas mensais mantêm
    cada uma pequena e rápida.
    """
    try:
        return spreadsheet.worksheet(nome_aba)
    except gspread.WorksheetNotFound:
        aba = spreadsheet.add_worksheet(title=nome_aba, rows=500, cols=len(CABECALHOS))
        # Adicionar cabeçalhos na primeira linha
        aba.append_row(CABECALHOS)
        logger.info("Aba criada: %s", nome_aba)
        return aba


def adicionar_transacao(
    tipo: str,
    valor: float,
    categoria: str,
    descricao: str,
    data_transacao: date,
) -> bool:
    """
    Adiciona uma linha à aba do mês correspondente na spreadsheet.
    Devolve True se sucesso, False se falhar (para marcar sincronizado na DB).

    Porquê devolver bool em vez de lançar excepção?
    O bot deve continuar a funcionar mesmo se o Sheets falhar.
    Uma excepção não tratada no handler do Telegram faria o bot crashar.
    Com bool, o bot.py pode avisar o utilizador sem crashar.
    """
    try:
        client = _get_client()
        spreadsheet = client.open_by_key(settings.google_sheet_id)

        meses_pt = {
            1: "Janeiro", 2: "Fevereiro", 3: "Março", 4: "Abril",
            5: "Maio", 6: "Junho", 7: "Julho", 8: "Agosto",
            9: "Setembro", 10: "Outubro", 11: "Novembro", 12: "Dezembro",
        }
        nome_aba = f"{data_transacao.year}-{data_transacao.month:02d} {meses_pt[data_transacao.month]}"
        aba = _get_ou_criar_aba(spreadsheet, nome_aba)

        valor_formatado = -valor if tipo == "despesa" else valor
        linha = [
            data_transacao.strftime("%d/%m/%Y"),
            tipo.capitalize(),
            categoria,
            descricao,
            valor_formatado,
        ]
        aba.append_row(linha)
        logger.info("Linha adicionada ao Sheets: %s %.2f€", categoria, valor)
        return True

    except Exception as exc:
        logger.error("Erro ao escrever no Sheets: %s", exc)
        return False
