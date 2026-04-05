import json
import logging
from datetime import date

import anthropic
from pydantic import BaseModel, field_validator

from config import settings

logger = logging.getLogger(__name__)

# ── Modelo de dados ────────────────────────────────────────────────────────────

CATEGORIAS = [
    "Alimentação",
    "Transporte",
    "Lazer",
    "Saúde",
    "Casa",
    "Roupa",
    "Educação",
    "Trabalho",
    "Outro",
]


class Transacao(BaseModel):
    tipo: str  # "despesa" | "rendimento"
    valor: float
    categoria: str
    descricao: str
    data: date

    @field_validator("valor")
    @classmethod
    def valor_positivo(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("O valor tem de ser positivo")
        return round(v, 2)

    @field_validator("tipo")
    @classmethod
    def tipo_valido(cls, v: str) -> str:
        if v not in ("despesa", "rendimento"):
            raise ValueError(f"Tipo inválido: {v}")
        return v

    def resumo(self) -> str:
        emoji = "💸" if self.tipo == "despesa" else "💰"
        sinal = "-" if self.tipo == "despesa" else "+"
        return (
            f"{emoji} *{self.descricao}*\n"
            f"Valor: `{sinal}{self.valor:.2f}€`\n"
            f"Categoria: {self.categoria}\n"
            f"Data: {self.data.strftime('%d/%m/%Y')}"
        )


# ── Prompt ─────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = f"""És um extractor de dados financeiros. A tua única função é analisar
mensagens em português e devolver um JSON estruturado.

Regras absolutas:
1. Responde APENAS com JSON válido. Sem texto antes ou depois.
2. Nunca inventes valores — se não houver valor claro, usa null.
3. A data de hoje é {date.today().isoformat()}. Usa-a se não for mencionada outra.
4. Categorias permitidas (usa EXACTAMENTE uma): {', '.join(CATEGORIAS)}
5. tipo é sempre "despesa" ou "rendimento" (nunca outra coisa)

Formato obrigatório:
{{
  "tipo": "despesa" | "rendimento",
  "valor": número em float (ex: 45.5) | null,
  "categoria": "uma das categorias acima",
  "descricao": "texto curto descritivo",
  "data": "YYYY-MM-DD"
}}

Exemplos:
- "gastei 8€ no McDonald's" → {{"tipo":"despesa","valor":8.0,"categoria":"Alimentação","descricao":"McDonald's","data":"{date.today().isoformat()}"}}
- "recebi salário 1200" → {{"tipo":"rendimento","valor":1200.0,"categoria":"Trabalho","descricao":"Salário","data":"{date.today().isoformat()}"}}
- "uber para o aeroporto 23.50" → {{"tipo":"despesa","valor":23.5,"categoria":"Transporte","descricao":"Uber aeroporto","data":"{date.today().isoformat()}"}}
"""


# ── Parser principal ───────────────────────────────────────────────────────────

client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)


async def parse_mensagem(texto: str) -> Transacao | None:
    """
    Envia a mensagem do utilizador ao Claude e devolve uma Transacao validada.
    Devolve None se não conseguir interpretar (valor ausente, mensagem irrelevante, etc.)
    """
    try:
        resposta = await client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=256, 
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": texto}],
        )

        json_texto = resposta.content[0].text.strip()

        if json_texto.startswith("```"):
            json_texto = json_texto.split("```")[1]
            if json_texto.startswith("json"):
                json_texto = json_texto[4:]

        dados = json.loads(json_texto)

        if dados.get("valor") is None:
            return None

        return Transacao(**dados)

    except json.JSONDecodeError:
        logger.warning("Claude devolveu JSON inválido para: %s", texto)
        return None
    except Exception as exc:
        logger.error("Erro no parse_mensagem: %s", exc)
        return None
