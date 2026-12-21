"""Fontes de ofertas: curadoria manual + APIs opcionais de PC.

Como eu alimento o site, em ordem de confiança:

1. **Curadoria manual** (`data/ofertas.json`) — fonte principal, e a
   única para console (Nintendo/PlayStation/Xbox). É assim que os sites
   de curadoria trabalham: alguém confere a loja, registra preço, data
   e link de afiliado. Não existe API pública oficial da eShop/PS Store
   para isso.
2. **Steam oficial** (store.steampowered.com) — promoções de PC em
   **reais** (cc=br), dezenas de ofertas com capa e link comum da loja
   (Steam não tem afiliado pra mim). A vitrine `featuredcategories`
   só traz 10 especiais, então junto a busca de especiais da loja
   (50 itens) e confirmo o preço de cada um em `appdetails`
   (price_overview). O resultado fica em cache commitado
   (`data/cache/steam.json`) e o gerador lê o cache: build offline
   continua cheio, e a data do card é a da coleta, não a do build.
   Atualizar: `python -m src.fontes --atualizar-steam`.
3. **CheapShark: fora.** A API cota em dólar e o site é só em reais —
   fonte removida do build e do workflow (nada de US$ na página).
4. **IsThereAnyDeal** — estrutura pronta, mas **desativada sem chave**:
   só funciona se a variável de ambiente `ITAD_API_KEY` existir. A
   chave é gratuita no cadastro de app deles (docs.isthereanydeal.com);
   sem ela, nem tento chamar. Nunca coloco chave no código nem no Git —
   no GitHub Actions ela iria como secret.

Amazon PA-API fica de fora por enquanto: ela exige conta de afiliado
com vendas qualificadas recentes para liberar acesso, então hoje meus
links da Amazon são os que eu gero manualmente no painel.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import unicodedata
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

from src.modelos import Oferta, OfertaInvalida

ITAD_URL = "https://api.isthereanydeal.com/deals/v2?limit=20&sort=-cut"
STEAM_CATEGORIAS_URL = (
    "https://store.steampowered.com/api/featuredcategories?cc=br&l=portuguese"
)
STEAM_BUSCA_URL = (
    "https://store.steampowered.com/search/results/"
    "?query&start=0&count=50&specials=1&cc=br&l=portuguese&json=1"
)
STEAM_DETALHES_URL = (
    "https://store.steampowered.com/api/appdetails"
    "?appids={appid}&cc=br&l=portuguese&filters=basic,price_overview"
)
STEAM_LIMITE = 60  # dezenas de ofertas, sem virar catálogo infinito
USER_AGENT = "PrecoHistoricoGames/1.0 (site de ofertas; contato via GitHub)"

BuscarJson = Callable[[str], object]


def buscar_json(url: str, timeout: int = 10) -> object:
    """GET JSON com a stdlib — sem dependência nova no projeto."""
    pedido = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
        return json.loads(resposta.read().decode("utf-8"))


def converter_itad(brutos: object, hoje: date) -> list[Oferta]:
    """Converte deals do IsThereAnyDeal (formato /deals/v2, defensivo)."""
    ofertas: list[Oferta] = []
    itens = brutos.get("list", []) if isinstance(brutos, dict) else []
    for item in itens:
        try:
            deal = item["deal"]
            titulo = str(item["title"]).strip()
            preco = float(deal["price"]["amount"])
            moeda = str(deal["price"].get("currency", "")).upper()
            normal = float(deal["regular"]["amount"])
            desconto = int(deal["cut"])
            loja = str(deal["shop"]["name"])
            link = str(deal["url"])
        except (KeyError, TypeError, ValueError):
            continue
        if preco <= 0 or moeda != "BRL":  # site só em reais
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


def _chave_oferta(oferta: Oferta) -> tuple[str, str]:
    """Título+loja normalizados: 'Hades™' na Steam = 'Hades' curado."""
    titulo = oferta.titulo.replace("™", "").replace("®", "").replace("©", "")
    titulo = unicodedata.normalize("NFKD", titulo)
    titulo = "".join(c for c in titulo if not unicodedata.combining(c))
    titulo = re.sub(r"[^a-z0-9]+", " ", titulo.lower()).strip()
    return (titulo, oferta.loja.lower())


def mesclar(curadas: list[Oferta], automaticas: list[Oferta]) -> list[Oferta]:
    """Curadoria manda: automática repetida (título+loja) fica fora.

    O mesmo jogo em outra loja (ex.: Nuuvem curado x Steam automático)
    continua entrando — comparar loja é parte do site.
    """
    vistos = {_chave_oferta(o) for o in curadas}
    resultado = list(curadas)
    for oferta in automaticas:
        chave = _chave_oferta(oferta)
        if chave not in vistos:
            resultado.append(oferta)
            vistos.add(chave)
    return resultado


# ---------------------------------------------------------------- Steam
# A vitrine de categorias só devolve 10 especiais; a busca de especiais
# da loja devolve 50 (nome + capa pequena, sem preço). Junto as duas e
# confirmo preço/desconto de cada app em appdetails?filters=price_overview
# — só entra o que a própria Steam cotar em BRL com desconto.


def _item_steam_categoria(bruto: dict) -> dict | None:
    try:
        appid = int(bruto["id"])
        final = int(bruto["final_price"])
        inicial = int(bruto["original_price"])
        desconto = int(bruto["discount_percent"])
    except (KeyError, TypeError, ValueError):
        return None
    if final <= 0 or desconto <= 0 or bruto.get("currency") != "BRL":
        return None
    expira = bruto.get("discount_expiration")
    return {
        "appid": appid,
        "nome": str(bruto.get("name") or "").strip(),
        "preco_final_centavos": final,
        "preco_inicial_centavos": inicial,
        "desconto_pct": desconto,
        "imagem": bruto.get("large_capsule_image") or bruto.get("header_image"),
        "imagem_reserva": bruto.get("small_capsule_image"),
        "validade": (
            datetime.fromtimestamp(int(expira), tz=timezone.utc).date().isoformat()
            if expira
            else None
        ),
    }


def _appid_do_logo(logo: str) -> int | None:
    achado = re.search(r"/apps/(\d+)/", logo or "")
    return int(achado.group(1)) if achado else None


def coletar_steam(buscar: BuscarJson = buscar_json) -> list[dict]:
    """Coleta especiais da Steam BR; item sem preço confirmado fica fora."""
    itens: dict[int, dict] = {}
    categorias = buscar(STEAM_CATEGORIAS_URL)
    especiais = (
        categorias.get("specials", {}).get("items", [])
        if isinstance(categorias, dict)
        else []
    )
    for bruto in especiais:
        item = _item_steam_categoria(bruto) if isinstance(bruto, dict) else None
        if item and item["nome"]:
            itens[item["appid"]] = item

    busca = buscar(STEAM_BUSCA_URL)
    candidatos = busca.get("items", []) if isinstance(busca, dict) else []
    for candidato in candidatos:
        if len(itens) >= STEAM_LIMITE:
            break
        if not isinstance(candidato, dict):
            continue
        appid = _appid_do_logo(str(candidato.get("logo") or ""))
        nome = str(candidato.get("name") or "").strip()
        if not appid or not nome or appid in itens:
            continue
        try:
            detalhes = buscar(STEAM_DETALHES_URL.format(appid=appid))
            dados = detalhes[str(appid)]["data"]
            preco = dados["price_overview"]
            # Capa real que a Steam devolve (header com hash nos jogos
            # novos). Montar capsule_616x353 na mão quebra: 404.
            capa = dados.get("header_image") or dados.get("capsule_image")
            final = int(preco["final"])
            inicial = int(preco["initial"])
            desconto = int(preco["discount_percent"])
            moeda = preco["currency"]
        except Exception:
            continue  # sem confirmação da Steam, não invento preço
        if final <= 0 or desconto <= 0 or moeda != "BRL":
            continue
        itens[appid] = {
            "appid": appid,
            "nome": nome,
            "preco_final_centavos": final,
            "preco_inicial_centavos": inicial,
            "desconto_pct": desconto,
            "imagem": capa,
            "imagem_reserva": candidato.get("logo"),
            "validade": None,  # appdetails não informa; não chuto prazo
        }
    return sorted(itens.values(), key=lambda i: -i["desconto_pct"])[:STEAM_LIMITE]


def converter_steam(itens: object, conferido_em: date) -> list[Oferta]:
    """Itens do cache Steam viram Ofertas PC/BRL com fonte e data."""
    ofertas: list[Oferta] = []
    if not isinstance(itens, list):
        return ofertas
    for item in itens:
        if not isinstance(item, dict):
            continue
        try:
            appid = int(item["appid"])
            preco = int(item["preco_final_centavos"]) / 100
            antigo = int(item["preco_inicial_centavos"]) / 100
            desconto = int(item["desconto_pct"])
        except (KeyError, TypeError, ValueError):
            continue
        if preco <= 0 or desconto <= 0:
            continue
        try:
            ofertas.append(
                Oferta.de_dict(
                    {
                        "titulo": str(item.get("nome") or "").strip(),
                        "plataforma": "PC",
                        "loja": "Steam",
                        "preco_novo": preco,
                        "preco_antigo": antigo if antigo > preco else None,
                        "desconto_pct": desconto if desconto < 100 else None,
                        # Não sei o histórico da Steam: não marco o selo.
                        "historico": False,
                        "conferido_em": conferido_em.isoformat(),
                        "validade": item.get("validade"),
                        "link": f"https://store.steampowered.com/app/{appid}/",
                        "fonte": "Steam API",
                        "moeda": "BRL",
                        "imagem": item.get("imagem"),
                        "imagem_reserva": item.get("imagem_reserva"),
                    }
                )
            )
        except OfertaInvalida:
            continue
    return ofertas


def _cache_steam(raiz: Path) -> Path:
    return raiz / "data" / "cache" / "steam.json"


def atualizar_cache_steam(
    raiz: Path, buscar: BuscarJson = buscar_json
) -> list[Oferta]:
    """Busca na Steam e grava o cache commitado; retorna as ofertas."""
    itens = coletar_steam(buscar)
    if not itens:
        raise RuntimeError("Steam não retornou nenhuma oferta confirmada")
    cache = _cache_steam(raiz)
    cache.parent.mkdir(parents=True, exist_ok=True)
    agora = datetime.now(timezone.utc)
    cache.write_text(
        json.dumps(
            {"coletado_em": agora.isoformat(), "itens": itens},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    return converter_steam(itens, agora.date())


def ofertas_steam_cache(raiz: Path) -> list[Oferta]:
    """Lê o cache commitado (build offline); data do card = coleta."""
    cache = _cache_steam(raiz)
    if not cache.exists():
        return []
    try:
        dados = json.loads(cache.read_text(encoding="utf-8"))
        coletado = datetime.fromisoformat(dados["coletado_em"]).date()
    except (ValueError, KeyError, TypeError, AttributeError):
        return []
    return converter_steam(dados.get("itens", []), coletado)


def ofertas_steam(raiz: Path, buscar: BuscarJson = buscar_json) -> list[Oferta]:
    """Atualiza da Steam; sem rede, cai pro último cache."""
    try:
        return atualizar_cache_steam(raiz, buscar)
    except Exception:
        return ofertas_steam_cache(raiz)


def main() -> int:
    parser = argparse.ArgumentParser(description="Atualiza caches das fontes")
    parser.add_argument(
        "--atualizar-steam",
        action="store_true",
        help="coleta promoções da Steam BR e grava data/cache/steam.json",
    )
    args = parser.parse_args()
    raiz = Path(__file__).resolve().parent.parent
    if args.atualizar_steam:
        ofertas = atualizar_cache_steam(raiz)
        print(f"Steam: {len(ofertas)} ofertas em data/cache/steam.json")
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
