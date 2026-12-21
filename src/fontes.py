"""Fontes de ofertas: curadoria manual + APIs opcionais de PC.

Como eu alimento o site, em ordem de confiança:

1. **Curadoria manual** (`data/ofertas.json`) — fonte principal, e a
   única para console (Nintendo/PlayStation/Xbox). É assim que os sites
   de curadoria trabalham: alguém confere a loja, registra preço, data
   e link de afiliado. Não existe API pública oficial da eShop/PS Store
   para isso.
2. **CheapShark** (https://www.cheapshark.com/api/1.0/deals) — API
   pública e sem chave, só PC. Preços em **USD**, então o card mostra
   US$ e avisa a fonte; nunca converto com câmbio inventado. Opcional:
   só entra com `--com-apis`, usa cache em `data/cache/` e, se a rede
   falhar, cai pro cache ou simplesmente não entra — o build offline
   nunca quebra por causa dela.
3. **IsThereAnyDeal** — estrutura pronta, mas **desativada sem chave**:
   só funciona se a variável de ambiente `ITAD_API_KEY` existir. A
   chave é gratuita no cadastro de app deles (docs.isthereanydeal.com);
   sem ela, nem tento chamar. Nunca coloco chave no código nem no Git —
   no GitHub Actions ela iria como secret.

Amazon PA-API fica de fora por enquanto: ela exige conta de afiliado
com vendas qualificadas recentes para liberar acesso, então hoje meus
links da Amazon são os que eu gero manualmente no painel.
"""
from __future__ import annotations

import json
import os
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

from src.modelos import Oferta, OfertaInvalida

CHEAPSHARK_URL = (
    "https://www.cheapshark.com/api/1.0/deals"
    "?storeID=1&onSale=1&sortBy=Savings&pageSize=20"
)
ITAD_URL = "https://api.isthereanydeal.com/deals/v2?limit=20&sort=-cut"
USER_AGENT = "PrecoHistoricoGames/1.0 (site de ofertas; contato via GitHub)"

# Só mapeio loja que eu tenho certeza; o resto fica genérico e honesto.
LOJAS_CHEAPSHARK = {"1": "Steam"}

BuscarJson = Callable[[str], object]


def buscar_json(url: str, timeout: int = 10) -> object:
    """GET JSON com a stdlib — sem dependência nova no projeto."""
    pedido = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
        return json.loads(resposta.read().decode("utf-8"))


def converter_cheapshark(brutos: object, hoje: date) -> list[Oferta]:
    """Converte a resposta do CheapShark em Ofertas (PC, USD)."""
    ofertas: list[Oferta] = []
    if not isinstance(brutos, list):
        return ofertas
    for item in brutos:
        try:
            titulo = str(item["title"]).strip()
            preco = float(item["salePrice"])
            normal = float(item["normalPrice"])
            desconto = round(float(item["savings"]))
            deal_id = str(item["dealID"])
        except (KeyError, TypeError, ValueError):
            continue  # item torto da API não derruba o site
        if preco <= 0 or not titulo:
            continue
        loja = LOJAS_CHEAPSHARK.get(str(item.get("storeID")), "Loja de PC")
        try:
            ofertas.append(
                Oferta.de_dict(
                    {
                        "titulo": titulo,
                        "plataforma": "PC",
                        "loja": loja,
                        "preco_novo": preco,
                        "preco_antigo": normal if normal > preco else None,
                        "desconto_pct": desconto if 0 < desconto < 100 else None,
                        "historico": desconto >= 90,
                        "conferido_em": hoje.isoformat(),
                        "link": f"https://www.cheapshark.com/redirect?dealID={deal_id}",
                        "nota": "Preço em dólar via CheapShark — confere o valor final em reais na loja.",
                        "fonte": "CheapShark API",
                        "moeda": "USD",
                    }
                )
            )
        except OfertaInvalida:
            continue
    return ofertas


def ofertas_cheapshark(
    raiz: Path,
    hoje: date | None = None,
    buscar: BuscarJson = buscar_json,
) -> list[Oferta]:
    """Busca no CheapShark com cache; offline = cache velho ou nada."""
    hoje = hoje or date.today()
    cache = raiz / "data" / "cache" / "cheapshark.json"
    try:
        brutos = buscar(CHEAPSHARK_URL)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(
            json.dumps(
                {
                    "coletado_em": datetime.now(timezone.utc).isoformat(),
                    "deals": brutos,
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except Exception:
        # Sem rede (ou API fora do ar): usa o último cache, se existir.
        if not cache.exists():
            return []
        try:
            brutos = json.loads(cache.read_text(encoding="utf-8")).get("deals", [])
        except (ValueError, AttributeError):
            return []
    return converter_cheapshark(brutos, hoje)


def converter_itad(brutos: object, hoje: date) -> list[Oferta]:
    """Converte deals do IsThereAnyDeal (formato /deals/v2, defensivo)."""
    ofertas: list[Oferta] = []
    itens = brutos.get("list", []) if isinstance(brutos, dict) else []
    for item in itens:
        try:
            deal = item["deal"]
            titulo = str(item["title"]).strip()
            preco = float(deal["price"]["amount"])
            moeda = str(deal["price"].get("currency", "USD")).upper()
            normal = float(deal["regular"]["amount"])
            desconto = int(deal["cut"])
            loja = str(deal["shop"]["name"])
            link = str(deal["url"])
        except (KeyError, TypeError, ValueError):
            continue
        if preco <= 0 or moeda not in ("BRL", "USD"):
            continue
        try:
            ofertas.append(
                Oferta.de_dict(
                    {
                        "titulo": titulo,
                        "plataforma": "PC",
                        "loja": loja,
                        "preco_novo": preco,
                        "preco_antigo": normal if normal > preco else None,
                        "desconto_pct": desconto if 0 < desconto < 100 else None,
                        "historico": desconto >= 90,
                        "conferido_em": hoje.isoformat(),
                        "link": link,
                        "fonte": "IsThereAnyDeal API",
                        "moeda": moeda,
                    }
                )
            )
        except OfertaInvalida:
            continue
    return ofertas


def ofertas_itad(
    hoje: date | None = None,
    buscar: BuscarJson = buscar_json,
    api_key: str | None = None,
) -> list[Oferta]:
    """ITAD só com chave no ambiente; sem chave, fonte desligada."""
    chave = api_key if api_key is not None else os.environ.get("ITAD_API_KEY", "")
    if not chave.strip():
        return []
    hoje = hoje or date.today()
    try:
        # A chave vai no header, nunca na URL (que vaza em log).
        pedido = urllib.request.Request(
            ITAD_URL,
            headers={"User-Agent": USER_AGENT, "ITAD-API-Key": chave.strip()},
        )
        with urllib.request.urlopen(pedido, timeout=10) as resposta:
            brutos = json.loads(resposta.read().decode("utf-8"))
    except Exception:
        return []
    return converter_itad(brutos, hoje)


def mesclar(curadas: list[Oferta], automaticas: list[Oferta]) -> list[Oferta]:
    """Curadoria manda: automática repetida (título+plataforma) fica fora."""
    vistos = {(o.titulo.lower(), o.plataforma) for o in curadas}
    resultado = list(curadas)
    for oferta in automaticas:
        chave = (oferta.titulo.lower(), oferta.plataforma)
        if chave not in vistos:
            resultado.append(oferta)
            vistos.add(chave)
    return resultado
