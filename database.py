"""
database.py — Camada de persistência com SQLAlchemy + SQLite

Porquê SQLAlchemy em vez de SQL directo (sqlite3)?
  - SQL directo obriga a escrever strings SQL à mão, sem validação de tipos
  - SQLAlchemy mapeia tabelas para classes Python — trabalhas com objectos,
    não com strings. Erros de tipo são apanhados em Python antes de chegar à DB.
  - Quando quiseres migrar para Postgres (Fase 4), mudas apenas DATABASE_URL.
    O resto do código não toca.

Porquê SQLite em vez de Postgres agora?
  - SQLite é um ficheiro local. Zero configuração, zero custo, zero servidor.
  - Para 1 utilizador com algumas transações por dia é mais do que suficiente.
  - Postgres só faz sentido com múltiplos utilizadores a escrever em simultâneo.
"""

from datetime import date, datetime

from sqlalchemy import (
    create_engine,
    Column,
    Integer,
    Float,
    String,
    Date,
    DateTime,
    Boolean,
)
from sqlalchemy.orm import DeclarativeBase, Session

# ── Engine ─────────────────────────────────────────────────────────────────────
DATABASE_URL = "sqlite:///./financebot.db"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})


# ── Modelo ─────────────────────────────────────────────────────────────────────
class Base(DeclarativeBase):
    pass


class TransacaoDB(Base):
    """
    Tabela 'transacoes' na base de dados.

    Campos além dos óbvios:
      - user_id: preparação para multi-utilizador (Fase 4). Mesmo que agora
        só uses tu, guardar o user_id desde o início evita uma migração dolorosa.
      - sincronizado: flag que indica se esta linha já foi escrita no Sheets.
        Útil se o Sheets estiver temporariamente inacessível — podemos
        re-sincronizar as linhas com sincronizado=False mais tarde.
      - criado_em: timestamp de quando foi registado no bot (diferente de 'data',
        que é a data da transação que o utilizador indicou).
    """

    __tablename__ = "transacoes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=False, index=True)
    tipo = Column(String, nullable=False)        # "despesa" | "rendimento"
    valor = Column(Float, nullable=False)
    categoria = Column(String, nullable=False)
    descricao = Column(String, nullable=False)
    data = Column(Date, nullable=False)          # data da transação
    sincronizado = Column(Boolean, default=False, nullable=False)
    criado_em = Column(DateTime, default=datetime.utcnow, nullable=False)


def init_db() -> None:
    """Cria as tabelas se não existirem. Seguro de chamar múltiplas vezes."""
    Base.metadata.create_all(bind=engine)


def guardar_transacao(
    user_id: int,
    tipo: str,
    valor: float,
    categoria: str,
    descricao: str,
    data: date,
) -> TransacaoDB:
    """
    Insere uma transação na DB e devolve o objecto criado (com o id gerado).

    Porquê uma função em vez de aceder ao Session directamente no bot.py?
    Separação de responsabilidades — o bot.py não sabe nada de SQL.
    Se amanhã mudares o esquema da DB, só tocas aqui.
    """
    with Session(engine) as session:
        transacao = TransacaoDB(
            user_id=user_id,
            tipo=tipo,
            valor=valor,
            categoria=categoria,
            descricao=descricao,
            data=data,
        )
        session.add(transacao)
        session.commit()
        session.refresh(transacao)  # carrega o id gerado pela DB
        return transacao


def marcar_sincronizado(transacao_id: int) -> None:
    """Marca uma transação como sincronizada com o Google Sheets."""
    with Session(engine) as session:
        transacao = session.get(TransacaoDB, transacao_id)
        if transacao:
            transacao.sincronizado = True
            session.commit()


def ultima_transacao(user_id: int) -> TransacaoDB | None:
    """Devolve a última transação do utilizador. Usado pelo /desfazer."""
    with Session(engine) as session:
        return (
            session.query(TransacaoDB)
            .filter(TransacaoDB.user_id == user_id)
            .order_by(TransacaoDB.criado_em.desc())
            .first()
        )


def apagar_transacao(transacao_id: int) -> bool:
    """Apaga uma transação por id. Devolve True se existia, False se não."""
    with Session(engine) as session:
        transacao = session.get(TransacaoDB, transacao_id)
        if not transacao:
            return False
        session.delete(transacao)
        session.commit()
        return True


def resumo_mensal(user_id: int, ano: int, mes: int) -> dict:
    """
    Agrega despesas e rendimentos do mês por categoria.
    Usado pelo comando /resumo.
    """
    with Session(engine) as session:
        transacoes = (
            session.query(TransacaoDB)
            .filter(
                TransacaoDB.user_id == user_id,
                TransacaoDB.data >= date(ano, mes, 1),
                TransacaoDB.data < date(ano, mes + 1, 1) if mes < 12 else date(ano + 1, 1, 1),
            )
            .all()
        )

    despesas: dict[str, float] = {}
    rendimentos: dict[str, float] = {}

    for t in transacoes:
        if t.tipo == "despesa":
            despesas[t.categoria] = despesas.get(t.categoria, 0) + t.valor
        else:
            rendimentos[t.categoria] = rendimentos.get(t.categoria, 0) + t.valor

    return {"despesas": despesas, "rendimentos": rendimentos}
