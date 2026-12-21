"""Fontes de ofertas: curadoria manual + APIs opcionais de PC.

Como eu alimento o site, em ordem de confiança:

1. **Curadoria manual** (`data/ofertas.json`) — fonte principal, e a
   única para console (Nintendo/PlayStation/Xbox). É assim que os sites
   de curadoria trabalham: alguém confere a loja, registra preço, data
   e link de afiliado. Não existe API pública oficial da eShop/PS Store
   para isso.
2. **Steam oficial** (store.steampowered.com) — promoções de PC em
   **reais** (cc=br), centenas de ofertas: pagino a busca de especiais
   (start/count) e confirmo o preço em `appdetails` em lote
   (price_overview, vários appids por chamada). Cache commitado em
   `data/cache/steam.json`; build offline lê o cache.
3. **GOG** (catalog.gog.com) — catálogo público com
   countryCode=BR&currencyCode=BRL: só entra o que vier cotado em
   BRL com desconto, paginado por `page`. Cache em
   `data/cache/gog.json`.
4. **Epic Games Store** — o GraphQL público não responde anônimo
   (404/conexão fechada nos testes); uso o endpoint público de
   promoções e só entra oferta paga com desconto cotada em BRL.
   Na prática ele quase só traz jogo grátis, então rende pouco —
   fica defensivo, com cache e fallback.
5. **CheapShark: fora.** A API cota em dólar e o site é só em reais —
   fonte removida do build e do workflow (nada de US$ na página).
6. **IsThereAnyDeal** — estrutura pronta, mas **desativada sem chave**:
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
import time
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
    "?query&start={start}&count=50&specials=1&cc=br&l=portuguese&json=1"
)
STEAM_DETALHES_URL = (
    "https://store.steampowered.com/api/appdetails"
    "?appids={appids}&cc=br&l=portuguese&filters=price_overview"
)
STEAM_LIMITE = 400  # centenas de ofertas confirmadas por coleta
STEAM_PAGINAS_MAX = 14  # teto de páginas da busca (50 por página)
GOG_URL = (
    "https://catalog.gog.com/v1/catalog?limit=48&page={pagina}"
    "&order=desc:discount&discounted=true&productType=in:game,pack"
    "&countryCode=BR&currencyCode=BRL"
)
GOG_LIMITE = 240
GOG_PAGINAS = 5
EPIC_URL = (
    "https://store-site-backend-static-ipv4.ak.epicgames.com/"
    "freeGamesPromotions?locale=pt-BR&country=BR&allowCountries=BR"
)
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


def _precos_steam_lote(appids, buscar):
    """price_overview em lote; lote que falha cai pra chamada unitária."""
    precos = {}
    for i in range(0, len(appids), 50):
        lote = appids[i : i + 50]
        try:
            detalhes = buscar(STEAM_DETALHES_URL.format(appids=",".join(map(str, lote))))
            if not isinstance(detalhes, dict):
                raise ValueError("resposta inesperada")
            for appid in lote:
                dados = (detalhes.get(str(appid)) or {}).get("data") or {}
                if dados.get("price_overview"):
                    precos[appid] = dados["price_overview"]
        except Exception:
            for appid in lote:  # sem confirmação da Steam, não invento
                try:
                    detalhes = buscar(STEAM_DETALHES_URL.format(appids=appid))
                    dados = detalhes[str(appid)]["data"]
                    precos[appid] = dados["price_overview"]
                except Exception:
                    continue
    return precos


def coletar_steam(buscar=buscar_json, dormir=time.sleep, limite=STEAM_LIMITE):
    """Vitrine + busca de especiais paginada, preço confirmado em lote."""
    itens = {}
    try:
        categorias = buscar(STEAM_CATEGORIAS_URL)
    except Exception:
        categorias = {}
    especiais = (
        categorias.get("specials", {}).get("items", [])
        if isinstance(categorias, dict)
        else []
    )
    for bruto in especiais:
        item = _item_steam_categoria(bruto) if isinstance(bruto, dict) else None
        if item and item["nome"]:
            itens[item["appid"]] = item

    candidatos = {}  # appid -> (nome, logo)
    for pagina in range(STEAM_PAGINAS_MAX):
        if len(itens) + len(candidatos) >= limite:
            break
        try:
            busca = buscar(STEAM_BUSCA_URL.format(start=pagina * 50))
        except Exception:
            break
        lista = busca.get("items", []) if isinstance(busca, dict) else []
        if not lista:
            break
        novos = 0
        for candidato in lista:
            if not isinstance(candidato, dict):
                continue
            appid = _appid_do_logo(str(candidato.get("logo") or ""))
            nome = str(candidato.get("name") or "").strip()
            if appid and nome and appid not in itens and appid not in candidatos:
                candidatos[appid] = (nome, candidato.get("logo"))
                novos += 1
        if novos == 0:  # página repetida/vazia: acabou a promoção nova
            break
        dormir(0.15)  # respiro entre páginas, sem martelar a loja

    precos = _precos_steam_lote(list(candidatos), buscar)
    for appid, (nome, logo) in candidatos.items():
        preco = precos.get(appid) or {}
        try:
            final = int(preco["final"]); inicial = int(preco["initial"])
            desconto = int(preco["discount_percent"]); moeda = preco["currency"]
        except (KeyError, TypeError, ValueError):
            continue
        if final <= 0 or desconto <= 0 or moeda != "BRL":
            continue
        # Capa grande derivada do logo oficial; se der 404 (jogo novo
        # com hash), o cliente cai pra reserva (o próprio logo).
        capa = None
        if logo and "capsule_sm_120.jpg" in logo:
            capa = logo.split("capsule_sm_120.jpg")[0] + "header.jpg"
        itens[appid] = {
            "appid": appid, "nome": nome,
            "preco_final_centavos": final,
            "preco_inicial_centavos": inicial,
            "desconto_pct": desconto,
            "imagem": capa or logo, "imagem_reserva": logo,
            "validade": None,
        }
    return sorted(itens.values(), key=lambda i: -i["desconto_pct"])[:limite]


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


# ----------------------------------------------------------------- GOG
# Catálogo público da própria loja. Sem currencyCode=BRL ele cota em
# dólar mesmo com countryCode=BR — por isso a moeda é conferida item
# a item e só BRL entra. Paginação por `page` (limit máx. 48).


def coletar_gog(buscar=buscar_json, dormir=time.sleep, limite=GOG_LIMITE):
    itens = {}
    for pagina in range(1, GOG_PAGINAS + 1):
        if len(itens) >= limite:
            break
        try:
            dados = buscar(GOG_URL.format(pagina=pagina))
        except Exception:
            break
        produtos = dados.get("products", []) if isinstance(dados, dict) else []
        if not produtos:
            break
        for produto in produtos:
            if not isinstance(produto, dict):
                continue
            preco = produto.get("price") or {}
            final = (preco.get("finalMoney") or {})
            base = (preco.get("baseMoney") or {})
            try:
                valor = float(final["amount"]); antigo = float(base["amount"])
                desconto = int(str(preco.get("discount", "")).strip("-%"))
            except (KeyError, TypeError, ValueError):
                continue
            if final.get("currency") != "BRL" or valor <= 0 or desconto <= 0:
                continue
            titulo = str(produto.get("title") or "").strip()
            link = str(produto.get("storeLink") or "").strip()
            if not titulo or not link:
                continue
            itens[str(produto.get("id") or titulo)] = {
                "id": str(produto.get("id") or ""),
                "nome": titulo,
                "preco_final": valor,
                "preco_inicial": antigo,
                "desconto_pct": desconto,
                "imagem": produto.get("coverHorizontal") or produto.get("coverVertical"),
                "imagem_reserva": produto.get("coverVertical"),
                "link": link,
                "validade": None,
            }
        dormir(0.15)
    return sorted(itens.values(), key=lambda i: -i["desconto_pct"])[:limite]


def converter_gog(itens, conferido_em):
    ofertas = []
    if not isinstance(itens, list):
        return ofertas
    for item in itens:
        if not isinstance(item, dict):
            continue
        try:
            preco = float(item["preco_final"]); antigo = float(item["preco_inicial"])
            desconto = int(item["desconto_pct"])
        except (KeyError, TypeError, ValueError):
            continue
        if preco <= 0 or desconto <= 0:
            continue
        try:
            ofertas.append(Oferta.de_dict({
                "titulo": str(item.get("nome") or "").strip(),
                "plataforma": "PC", "loja": "GOG",
                "preco_novo": preco,
                "preco_antigo": antigo if antigo > preco else None,
                "desconto_pct": desconto if desconto < 100 else None,
                "historico": False,
                "conferido_em": conferido_em.isoformat(),
                "validade": item.get("validade"),
                "link": item.get("link"),
                "fonte": "GOG API", "moeda": "BRL",
                "imagem": item.get("imagem"),
                "imagem_reserva": item.get("imagem_reserva"),
            }))
        except OfertaInvalida:
            continue
    return ofertas


# ---------------------------------------------------------------- Epic
# GraphQL público não responde anônimo (404/conexão fechada). O
# endpoint de promoções responde, mas quase só traz jogo grátis:
# só entra oferta paga com desconto cotada em BRL.


def coletar_epic(buscar=buscar_json):
    dados = buscar(EPIC_URL)
    elementos = (
        dados.get("data", {}).get("Catalog", {}).get("searchStore", {}).get("elements", [])
        if isinstance(dados, dict) else []
    )
    itens = []
    for elemento in elementos:
        if not isinstance(elemento, dict):
            continue
        total = ((elemento.get("price") or {}).get("totalPrice") or {})
        try:
            final = int(total["discountPrice"]) / 100
            antigo = int(total["originalPrice"]) / 100
        except (KeyError, TypeError, ValueError):
            continue
        if total.get("currencyCode") != "BRL" or final <= 0 or antigo <= final:
            continue
        slug = elemento.get("productSlug") or elemento.get("urlSlug")
        imagens = elemento.get("keyImages") or []
        capa = next((i.get("url") for i in imagens if i.get("type") in ("OfferImageWide", "DieselStoreFrontWide")), None)
        itens.append({
            "nome": str(elemento.get("title") or "").strip(),
            "preco_final": final, "preco_inicial": antigo,
            "desconto_pct": round((1 - final / antigo) * 100),
            "imagem": capa, "imagem_reserva": None,
            "link": f"https://store.epicgames.com/pt-BR/p/{slug}" if slug else None,
            "validade": None,
        })
    return [i for i in itens if i["nome"] and i["link"]]


def converter_epic(itens, conferido_em):
    ofertas = []
    if not isinstance(itens, list):
        return ofertas
    for item in itens:
        if not isinstance(item, dict):
            continue
        try:
            preco = float(item["preco_final"]); antigo = float(item["preco_inicial"])
            desconto = int(item["desconto_pct"])
        except (KeyError, TypeError, ValueError):
            continue
        if preco <= 0 or not (0 < desconto < 100):
            continue
        try:
            ofertas.append(Oferta.de_dict({
                "titulo": str(item.get("nome") or "").strip(),
                "plataforma": "PC", "loja": "Epic Games Store",
                "preco_novo": preco,
                "preco_antigo": antigo if antigo > preco else None,
                "desconto_pct": desconto, "historico": False,
                "conferido_em": conferido_em.isoformat(),
                "validade": item.get("validade"),
                "link": item.get("link"),
                "fonte": "Epic API", "moeda": "BRL",
                "imagem": item.get("imagem"),
                "imagem_reserva": item.get("imagem_reserva"),
            }))
        except OfertaInvalida:
            continue
    return ofertas


def _atualizar_cache(raiz, nome, coletar, converter, buscar):
    itens = coletar(buscar)
    cache = raiz / "data" / "cache" / f"{nome}.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    agora = datetime.now(timezone.utc)
    cache.write_text(json.dumps(
        {"coletado_em": agora.isoformat(), "itens": itens},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return converter(itens, agora.date())


def _ofertas_cache(raiz, nome, converter):
    cache = raiz / "data" / "cache" / f"{nome}.json"
    if not cache.exists():
        return []
    try:
        dados = json.loads(cache.read_text(encoding="utf-8"))
        coletado = datetime.fromisoformat(dados["coletado_em"]).date()
    except (ValueError, KeyError, TypeError, AttributeError):
        return []
    return converter(dados.get("itens", []), coletado)


def atualizar_cache_gog(raiz, buscar=buscar_json):
    ofertas = _atualizar_cache(raiz, "gog", coletar_gog, converter_gog, buscar)
    if not ofertas:
        raise RuntimeError("GOG não retornou oferta em BRL")
    return ofertas


def ofertas_gog_cache(raiz):
    return _ofertas_cache(raiz, "gog", converter_gog)


def ofertas_gog(raiz, buscar=buscar_json):
    try:
        return atualizar_cache_gog(raiz, buscar)
    except Exception:
        return ofertas_gog_cache(raiz)


def atualizar_cache_epic(raiz, buscar=buscar_json):
    return _atualizar_cache(raiz, "epic", coletar_epic, converter_epic, buscar)


def ofertas_epic_cache(raiz):
    return _ofertas_cache(raiz, "epic", converter_epic)


def ofertas_epic(raiz, buscar=buscar_json):
    try:
        return atualizar_cache_epic(raiz, buscar)
    except Exception:
        return ofertas_epic_cache(raiz)



def main() -> int:
    parser = argparse.ArgumentParser(description="Atualiza caches das fontes")
    parser.add_argument("--atualizar-steam", action="store_true",
                        help="coleta promoções da Steam BR p/ data/cache/steam.json")
    parser.add_argument("--atualizar-gog", action="store_true",
                        help="coleta promoções da GOG em BRL p/ data/cache/gog.json")
    parser.add_argument("--atualizar-epic", action="store_true",
                        help="coleta promoções da Epic em BRL p/ data/cache/epic.json")
    parser.add_argument("--atualizar-tudo", action="store_true",
                        help="Steam + GOG + Epic")
    args = parser.parse_args()
    raiz = Path(__file__).resolve().parent.parent
    fez = False
    if args.atualizar_steam or args.atualizar_tudo:
        print(f"Steam: {len(atualizar_cache_steam(raiz))} ofertas")
        fez = True
    if args.atualizar_gog or args.atualizar_tudo:
        print(f"GOG: {len(atualizar_cache_gog(raiz))} ofertas")
        fez = True
    if args.atualizar_epic or args.atualizar_tudo:
        print(f"Epic: {len(atualizar_cache_epic(raiz))} ofertas")
        fez = True
    if fez:
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
