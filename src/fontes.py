"""Fontes de ofertas: curadoria manual + APIs opcionais de PC.

Como eu alimento o site, em ordem de confiança:

1. **Curadoria manual** (`data/ofertas.json`) — destaques. Alguém
   confere a loja, registra preço, data e link de afiliado.
1a. **PlayStation Store (automática, em reais).** O site da loja usa
   GraphQL público (`web.np.playstation.com/api/graphql/v1/op`,
   operação `categoryGridRetrieve` com hash persistido, sem login) —
   pagino a categoria de ofertas das Américas
   (`35027334-375e-423b-b500-0d4d85eff784`, WM_AM_DEALS) com locale
   pt-BR e filtro de jogo completo: só entra preço formatado em R$
   com desconto real, fora preço exclusivo de assinatura. A grade
   não informa validade nem gênero por item (gênero eu marco pelas
   páginas filtradas por gênero da própria grade). Cache em
   `data/cache/playstation.json`. Se a Sony rotacionar o hash da
   operação, a coleta falha e o build usa o último cache — o hash
   novo sai do bundle/devtools da loja.
1b. **Xbox/Microsoft Store (automática, em reais).** A lista pública
   de ofertas pt-br (`microsoft.com/pt-br/store/deals/games/xbox`,
   paginada por `skipitems`) é só o catálogo (título, productId,
   capa, link); confirmo cada preço no Display Catalog público da
   Microsoft (`displaycatalog.mp.microsoft.com/v7.0/products`,
   `market=BR&languages=pt-br`, lotes de bigIds): só entra jogo com
   disponibilidade de compra cotada em BRL, desconto real e
   validade quando a fonte informa o fim da oferta. Cache em
   `data/cache/xbox.json`.
1c. **eShop Brasil (automática, Nintendo em reais).** A loja da
   Nintendo BR usa busca Algolia pública no navegador (índice
   `store_all_products_pt_br`, chave de busca pública embutida no
   site) com a faceta de promoções; eu uso essa lista só como
   catálogo (título, nsuid, capa, gênero) e confirmo cada preço na
   API de preços da própria Nintendo
   (`api.ec.nintendo.com/v1/price?country=BR&lang=pt`, lotes de 50):
   só entra `sales_status=onsale` com desconto cotado em BRL e
   validade futura. O índice antigo `ncom_game_pt_br` está congelado
   em 2022 — não uso preço dele. Cache em `data/cache/eshop.json`.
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

9. **Físicos/hardware/periféricos (automático, KaBuM em reais).** Card
   de "buscar na Amazon" ninguém clica, então essas áreas vêm do
   catálogo público que o próprio site da KaBuM usa
   (`servicespub.prod.api.aws.grupokabum.com.br/catalog/v2/
   products-by-category/<categoria>`, sem login): produto real, foto,
   preço em **R$** (o destaque é o preço no Pix, `price_with_discount`;
   o preço cheio/cartão vai como preço antigo e na nota), desconto
   calculado dos dois preços e link direto do produto. Classifico pelo
   `menu` que a fonte informa (console/controle/jogo físico/mouse/
   teclado/headset/monitor/cadeira/mousepad/webcam-microfone/SSD),
   só entra disponível, sem pré-venda e com desconto de pelo menos 5%,
   com teto por categoria. Cache em `data/cache/fisicos-auto.json`;
   sem rede, o build usa o último cache e, sem cache, os cards de
   busca curados. Testei as outras lojas em 21/12/2026 e elas barram
   leitura automática sem login — não contorno bloqueio: TerabyteShop
   (Cloudflare 403), Pichau (403), Magazine Luiza e Casas Bahia
   (Akamai 403), Shopee (403 pedindo login) e Americanas (produtos só
   no cliente, sem API pública utilizável).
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

from dataclasses import replace

from src.modelos import ItemFisico, Oferta, OfertaInvalida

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
# Busca pública da loja Nintendo BR (Algolia): app + chave search-only
# embutidos no site nintendo.com/pt-br — não é credencial privada.
ESHOP_ALGOLIA_URL = (
    "https://U3B6GR4UA3-dsn.algolia.net/1/indexes/"
    "store_all_products_pt_br/query"
)
ESHOP_ALGOLIA_APP = "U3B6GR4UA3"
ESHOP_ALGOLIA_KEY = "a29c6927638bfd8cee23993e51e721c9"
ESHOP_PRECO_URL = "https://api.ec.nintendo.com/v1/price?country=BR&lang=pt&ids={ids}"
ESHOP_LIMITE = 600
# Segmentos pra furar o teto de 1.000 hits do Algolia com variedade:
# plataforma x faixa de preço, 100 por segmento.
ESHOP_SEGMENTOS = [
    ["deals:Ofertas", f"platform:{plat}", f"priceRange:{faixa}"]
    for plat in ("Nintendo Switch", "Nintendo Switch 2")
    for faixa in (
        "R$ 0,01 - R$ 49,99", "R$ 50 - R$ 149,99",
        "R$ 150 - R$ 249,99", "R$ 250+",
    )
]

# Gênero canônico do site a partir do rótulo de cada fonte. Só mapeio
# o que a fonte diz — sem gênero na fonte, o card fica fora do filtro.
_GENEROS_MAPA = {
    "action": "Ação", "ação": "Ação",
    "adventure": "Aventura", "aventura": "Aventura",
    "rpg": "RPG", "role-playing": "RPG", "role_playing": "RPG",
    "racing": "Corrida", "corrida": "Corrida", "corridas": "Corrida",
    "sports": "Esporte", "esporte": "Esporte", "desporto": "Esporte",
    "horror": "Terror", "terror": "Terror",
    "strategy": "Estratégia", "estratégia": "Estratégia",
    "simulation": "Simulação", "simulação": "Simulação",
    "platformer": "Plataforma", "plataforma": "Plataforma",
    "indie": "Indie", "casual": "Casual",
    "puzzle": "Quebra-cabeça", "quebra-cabeça": "Quebra-cabeça",
    "fighting": "Luta", "luta": "Luta",
    "shooter": "Tiro", "shooting": "Tiro", "tiro": "Tiro",
    "arcade": "Arcade",
    # Chaves de faceta da PS Store / categoria do Display Catalog Xbox
    "role_playing_games": "RPG", "role playing": "RPG",
    "first_person_shooter": "Tiro",
    "action & adventure": "Ação", "racing & flying": "Corrida",
    "puzzle & trivia": "Quebra-cabeça",
}


def normalizar_generos(brutos) -> list[str]:
    generos: list[str] = []
    for bruto in brutos or []:
        if isinstance(bruto, dict):
            bruto = bruto.get("description") or bruto.get("name") or bruto.get("label") or bruto.get("slug")
        canonico = _GENEROS_MAPA.get(str(bruto or "").strip().lower())
        if canonico and canonico not in generos:
            generos.append(canonico)
    return generos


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
    resultado = list(curadas)
    posicao = {_chave_oferta(o): i for i, o in enumerate(resultado)}
    for oferta in automaticas:
        chave = _chave_oferta(oferta)
        if chave not in posicao:
            posicao[chave] = len(resultado)
            resultado.append(oferta)
        else:
            # Curadoria vence no preço, mas aproveito gênero/capa da
            # fonte automática quando o registro manual não tem.
            atual = resultado[posicao[chave]]
            resultado[posicao[chave]] = replace(
                atual,
                generos=atual.generos or oferta.generos,
                imagem=atual.imagem or oferta.imagem,
                imagem_reserva=atual.imagem_reserva or oferta.imagem_reserva,
            )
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


def coletar_steam(buscar=buscar_json, dormir=time.sleep, limite=STEAM_LIMITE, generos_conhecidos=None, generos_max=80):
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
    itens = sorted(itens.values(), key=lambda i: -i["desconto_pct"])[:limite]
    # Gênero: appdetails só devolve genres em chamada unitária. Reuso o
    # que já está no cache e busco no máximo `generos_max` novos por
    # coleta (a varredura horária completa o resto aos poucos).
    conhecidos = generos_conhecidos or {}
    buscados = 0
    for item in itens:
        if item.get("generos"):
            continue
        if conhecidos.get(item["appid"]):
            item["generos"] = conhecidos[item["appid"]]
            continue
        if buscados >= generos_max:
            item["generos"] = []
            continue
        buscados += 1
        try:
            detalhes = buscar(
                "https://store.steampowered.com/api/appdetails"
                f"?appids={item['appid']}&cc=br&l=portuguese&filters=genres"
            )
            dados = detalhes[str(item["appid"])]["data"]
            item["generos"] = normalizar_generos(dados.get("genres"))
        except Exception:
            item["generos"] = []
        dormir(0.05)
    # Terror/Plataforma/Corrida/Esporte também vêm das tags oficiais da
    # busca de especiais da Steam (gênero sozinho não cobre todos).
    por_appid = {i["appid"]: i for i in itens}
    for tag, genero in ((699, "Corrida"), (701, "Esporte"),
                        (1667, "Terror"), (1625, "Plataforma")):
        for pagina in range(4):
            try:
                busca = buscar(
                    "https://store.steampowered.com/search/results/"
                    f"?query&start={pagina * 50}&count=50&specials=1"
                    f"&cc=br&l=portuguese&json=1&tags={tag}"
                )
            except Exception:
                break
            lista = busca.get("items", []) if isinstance(busca, dict) else []
            if not lista:
                break
            for candidato in lista:
                appid = _appid_do_logo(str(candidato.get("logo") or ""))
                item = por_appid.get(appid)
                if item is not None and genero not in (item.get("generos") or []):
                    item["generos"] = list(item.get("generos") or []) + [genero]
            dormir(0.1)
    return itens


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
                        "generos": item.get("generos") or [],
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
    conhecidos = {}
    cache_antigo = _cache_steam(raiz)
    if cache_antigo.exists():
        try:
            for item in json.loads(cache_antigo.read_text(encoding="utf-8")).get("itens", []):
                if item.get("generos"):
                    conhecidos[int(item["appid"])] = item["generos"]
        except Exception:
            conhecidos = {}
    itens = coletar_steam(buscar, generos_conhecidos=conhecidos)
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
                "generos": normalizar_generos(
                    list(produto.get("genres") or [])
                    + [t for t in (produto.get("tags") or [])
                       if str(t.get("slug") or "").lower() == "horror"]
                ),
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
                "generos": item.get("generos") or [],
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



# --------------------------------------------------------------- eShop
# Catálogo: busca Algolia pública da loja Nintendo BR (chave search-only
# embutida no site). Preço: API de preços da própria Nintendo, em
# lotes de 50 nsuids — só entra onsale em BRL com desconto e validade
# futura. Sem login, sem contornar bloqueio, respiro entre chamadas.


def _algolia_eshop(corpo: dict, timeout: int = 15) -> dict:
    pedido = urllib.request.Request(
        ESHOP_ALGOLIA_URL,
        data=json.dumps(corpo).encode("utf-8"),
        headers={
            "X-Algolia-API-Key": ESHOP_ALGOLIA_KEY,
            "X-Algolia-Application-Id": ESHOP_ALGOLIA_APP,
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
        return json.loads(resposta.read().decode("utf-8"))


def coletar_eshop(buscar_algolia=_algolia_eshop, buscar=buscar_json,
                  dormir=time.sleep, limite=ESHOP_LIMITE):
    candidatos: dict[str, dict] = {}
    atributos = [
        "title", "nsuid", "url", "platform", "productImageSquare",
        "gameGenreLabels", "editions", "isOnlyDlc", "dlcType",
        "availability", "popularityRank",
    ]
    for segmento in ESHOP_SEGMENTOS:
        try:
            dados = buscar_algolia({
                "query": "", "hitsPerPage": 100, "page": 0,
                "facetFilters": segmento,
                "attributesToRetrieve": atributos,
            })
        except Exception:
            continue
        for hit in dados.get("hits", []) if isinstance(dados, dict) else []:
            if not isinstance(hit, dict):
                continue
            nsuid = str(hit.get("nsuid") or "").strip()
            titulo = str(hit.get("title") or "").strip()
            edicoes = hit.get("editions") or []
            if not nsuid or not titulo or nsuid in candidatos:
                continue
            if hit.get("isOnlyDlc") or "Digital" not in edicoes:
                continue  # DLC/pacote de melhoria não é jogo em oferta
            if hit.get("dlcType") in ("Individual", "Pacote de melhoria"):
                continue
            candidatos[nsuid] = hit
        dormir(0.15)
    if not candidatos:
        return []
    # Confirma preço atual na Nintendo (lotes de 50, teto da API).
    precos: dict[str, dict] = {}
    ids = list(candidatos)
    for i in range(0, len(ids), 50):
        lote = ids[i:i + 50]
        try:
            dados = buscar(ESHOP_PRECO_URL.format(ids=",".join(lote)))
        except Exception:
            continue
        for preco in dados.get("prices", []) if isinstance(dados, dict) else []:
            precos[str(preco.get("title_id"))] = preco
        dormir(0.15)
    agora = datetime.now(timezone.utc)
    itens = []
    for nsuid, hit in candidatos.items():
        preco = precos.get(nsuid) or {}
        desconto = preco.get("discount_price") or {}
        regular = preco.get("regular_price") or {}
        try:
            final = float(desconto["raw_value"])
            antigo = float(regular["raw_value"])
            fim = datetime.fromisoformat(
                str(desconto["end_datetime"]).replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError):
            continue
        if (
            preco.get("sales_status") != "onsale"
            or desconto.get("currency") != "BRL"
            or regular.get("currency") != "BRL"
            or final <= 0 or antigo <= final or fim <= agora
        ):
            continue
        url = str(hit.get("url") or "")
        itens.append({
            "nsuid": nsuid,
            "nome": str(hit["title"]).strip(),
            "plataforma_loja": hit.get("platform"),
            "preco_final": final,
            "preco_inicial": antigo,
            "desconto_pct": round((1 - final / antigo) * 100),
            "imagem": hit.get("productImageSquare"),
            "imagem_reserva": None,
            "link": ("https://www.nintendo.com" + url) if url.startswith("/") else url,
            "validade": fim.date().isoformat(),
            "generos": normalizar_generos(hit.get("gameGenreLabels")),
            "popularidade": hit.get("popularityRank") or 999999,
        })
    itens.sort(key=lambda i: (-i["desconto_pct"], i["popularidade"], i["preco_final"]))
    return itens[:limite]


def converter_eshop(itens, conferido_em):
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
                "plataforma": "Nintendo", "loja": "eShop Brasil",
                "preco_novo": preco,
                "preco_antigo": antigo if antigo > preco else None,
                "desconto_pct": desconto, "historico": False,
                "conferido_em": conferido_em.isoformat(),
                "validade": item.get("validade"),
                "link": item.get("link"),
                "fonte": "eShop API", "moeda": "BRL",
                "imagem": item.get("imagem"),
                "imagem_reserva": item.get("imagem_reserva"),
                "generos": item.get("generos") or [],
            }))
        except OfertaInvalida:
            continue
    return ofertas


def atualizar_cache_eshop(raiz, buscar_algolia=_algolia_eshop, buscar=buscar_json):
    itens = coletar_eshop(buscar_algolia, buscar)
    if not itens:
        raise RuntimeError("eShop não retornou oferta confirmada em BRL")
    cache = raiz / "data" / "cache" / "eshop.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    agora = datetime.now(timezone.utc)
    cache.write_text(json.dumps(
        {"coletado_em": agora.isoformat(), "itens": itens},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return converter_eshop(itens, agora.date())


def ofertas_eshop_cache(raiz):
    return _ofertas_cache(raiz, "eshop", converter_eshop)


def ofertas_eshop(raiz, buscar_algolia=_algolia_eshop, buscar=buscar_json):
    try:
        return atualizar_cache_eshop(raiz, buscar_algolia, buscar)
    except Exception:
        return ofertas_eshop_cache(raiz)


# ---------------------------------------------------------- PlayStation
# GraphQL público da própria loja (o mesmo que o site chama no
# navegador, sem login): operação categoryGridRetrieve com hash
# persistido na categoria de ofertas das Américas, locale pt-BR.
# Só jogo completo (FULL_GAME) com preço em R$ e desconto real;
# preço exclusivo de assinatura (PS Plus) fica fora. A grade não
# informa validade — validade None e a varredura horária tira a
# oferta quando ela acaba. Gênero: a grade só dá faceta, então marco
# o gênero pelas páginas filtradas por gênero da própria grade.

PS_GRAPHQL_URL = "https://web.np.playstation.com/api/graphql/v1/op"
PS_CATEGORIA_OFERTAS = "35027334-375e-423b-b500-0d4d85eff784"  # WM_AM_DEALS
# Hash persistido da operação categoryGridRetrieve (whitelist da loja).
# Se a Sony rotacionar a query, a coleta falha e cai pro cache; o hash
# novo aparece no devtools da loja (extensions.persistedQuery).
PS_GRID_HASH = "4ce7d410a4db2c8b635a48c1dcec375906ff63b19dadd87e073f8fd0c0481d35"
PS_LIMITE = 600  # grade inteira paginada; teto só corta o rabo
PS_PAGINAS_MAX = 14  # 100 por página cobre os ~1.200 FULL_GAME da grade
PS_GENEROS_FACETA = (
    "ACTION", "ADVENTURE", "ARCADE", "PLATFORMER", "CASUAL", "SHOOTER",
    "ROLE_PLAYING_GAMES", "SIMULATION", "STRATEGY", "HORROR",
    "FIRST_PERSON_SHOOTER", "FIGHTING", "RACING", "SPORTS", "PUZZLE",
)


def _preco_reais_texto(texto) -> float | None:
    """'R$1.234,56' -> 1234.56; qualquer outra moeda/formato -> None."""
    achado = re.fullmatch(r"R\$\s*([\d.]+),(\d{2})", str(texto or "").strip())
    if not achado:
        return None
    return float(achado.group(1).replace(".", "") + "." + achado.group(2))


def _pagina_playstation(offset: int, filtros: list[str], tamanho: int = 100) -> dict:
    import urllib.parse

    variaveis = {
        "id": PS_CATEGORIA_OFERTAS,
        "pageArgs": {"size": tamanho, "offset": offset},
        "filterBy": filtros,
        "facetOptions": [],
    }
    params = urllib.parse.urlencode({
        "operationName": "categoryGridRetrieve",
        "variables": json.dumps(variaveis),
        "extensions": json.dumps(
            {"persistedQuery": {"version": 1, "sha256Hash": PS_GRID_HASH}}),
    })
    pedido = urllib.request.Request(
        f"{PS_GRAPHQL_URL}?{params}",
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "x-psn-store-locale-override": "pt-BR",
            "apollo-require-preflight": "true",
            "x-apollo-operation-name": "categoryGridRetrieve",
        },
    )
    with urllib.request.urlopen(pedido, timeout=20) as resposta:
        dados = json.loads(resposta.read().decode("utf-8"))
    grade = (dados.get("data") or {}).get("categoryGridRetrieve")
    if not isinstance(grade, dict):
        raise RuntimeError(f"PS Store sem grade: {str(dados)[:200]}")
    return grade


def _item_playstation(produto: dict) -> dict | None:
    preco = produto.get("price") or {}
    final = _preco_reais_texto(preco.get("discountedPrice"))
    antigo = _preco_reais_texto(preco.get("basePrice"))
    titulo = str(produto.get("name") or "").strip()
    pid = str(produto.get("id") or "").strip()
    if (
        not titulo or not pid or final is None or antigo is None
        or final <= 0 or antigo <= final
        or produto.get("storeDisplayClassification") != "FULL_GAME"
        or preco.get("isFree") or preco.get("isTiedToSubscription")
        or preco.get("isExclusive") or not preco.get("discountText")
    ):
        return None
    desconto = round((1 - final / antigo) * 100)
    if not (0 < desconto < 100):
        return None
    capas = {}
    for midia in produto.get("media") or []:
        if isinstance(midia, dict) and midia.get("type") == "IMAGE":
            capas.setdefault(midia.get("role"), midia.get("url"))
    return {
        "id": pid,
        "nome": titulo,
        "plataformas_loja": produto.get("platforms") or [],
        "preco_final": final,
        "preco_inicial": antigo,
        "desconto_pct": desconto,
        "imagem": (capas.get("GAMEHUB_COVER_ART") or capas.get("EDITION_KEY_ART")
                   or capas.get("MASTER") or capas.get("PORTRAIT_BANNER")),
        "imagem_reserva": capas.get("PORTRAIT_BANNER") or capas.get("MASTER"),
        "link": f"https://store.playstation.com/pt-br/product/{pid}",
        "validade": None,  # a grade não informa o fim da oferta
        "generos": [],
    }


def coletar_playstation(buscar_pagina=_pagina_playstation,
                        dormir=time.sleep, limite=PS_LIMITE):
    itens: dict[str, dict] = {}
    for pagina in range(PS_PAGINAS_MAX):
        try:
            grade = buscar_pagina(
                pagina * 100, ["storeDisplayClassification:FULL_GAME"])
        except Exception:
            break
        produtos = grade.get("products") or []
        if not produtos:
            break
        for produto in produtos:
            item = _item_playstation(produto) if isinstance(produto, dict) else None
            if item:
                itens[item["id"]] = item
        info = grade.get("pageInfo") or {}
        if info.get("isLast"):
            break
        dormir(0.15)  # respiro entre páginas, sem martelar a loja
    if not itens:
        return []
    # Mesmo título em versões PS4 / PS4+PS5: fica o menor preço.
    por_titulo: dict[str, dict] = {}
    for item in itens.values():
        chave = _chave_oferta_titulo(item["nome"])
        atual = por_titulo.get(chave)
        if atual is None or item["preco_final"] < atual["preco_final"]:
            por_titulo[chave] = item
    itens = {i["id"]: i for i in por_titulo.values()}
    # Gênero pelas páginas filtradas da própria grade (1ª página cada).
    for faceta in PS_GENEROS_FACETA:
        generos = normalizar_generos([faceta.lower()])
        if not generos:
            continue
        try:
            grade = buscar_pagina(0, [
                "storeDisplayClassification:FULL_GAME",
                f"productGenres:{faceta}",
            ])
        except Exception:
            continue
        for produto in grade.get("products") or []:
            item = itens.get(str((produto or {}).get("id") or ""))
            if item is not None:
                for genero in generos:
                    if genero not in item["generos"]:
                        item["generos"].append(genero)
        dormir(0.15)
    ordenados = sorted(
        itens.values(), key=lambda i: (-i["desconto_pct"], i["preco_final"]))
    return ordenados[:limite]


def _chave_oferta_titulo(titulo: str) -> str:
    texto = titulo.replace("™", "").replace("®", "").replace("©", "")
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", texto.lower()).strip()


def converter_playstation(itens, conferido_em):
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
                "plataforma": "PlayStation", "loja": "PS Store",
                "preco_novo": preco,
                "preco_antigo": antigo if antigo > preco else None,
                "desconto_pct": desconto, "historico": False,
                "conferido_em": conferido_em.isoformat(),
                "validade": item.get("validade"),
                "link": item.get("link"),
                "fonte": "PS Store API", "moeda": "BRL",
                "imagem": item.get("imagem"),
                "imagem_reserva": item.get("imagem_reserva"),
                "generos": item.get("generos") or [],
            }))
        except OfertaInvalida:
            continue
    return ofertas


def atualizar_cache_playstation(raiz, buscar_pagina=_pagina_playstation):
    itens = coletar_playstation(buscar_pagina)
    if not itens:
        raise RuntimeError("PS Store não retornou oferta confirmada em BRL")
    cache = raiz / "data" / "cache" / "playstation.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    agora = datetime.now(timezone.utc)
    cache.write_text(json.dumps(
        {"coletado_em": agora.isoformat(), "itens": itens},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return converter_playstation(itens, agora.date())


def ofertas_playstation_cache(raiz):
    return _ofertas_cache(raiz, "playstation", converter_playstation)


def ofertas_playstation(raiz, buscar_pagina=_pagina_playstation):
    try:
        return atualizar_cache_playstation(raiz, buscar_pagina)
    except Exception:
        return ofertas_playstation_cache(raiz)


# ----------------------------------------------------------------- Xbox
# Catálogo: lista pública de ofertas Xbox pt-br da Microsoft Store
# (JSON embutido na página, paginado por skipitems). Preço: Display
# Catalog público da Microsoft (market=BR, languages=pt-br) em lotes
# de bigIds — só entra jogo com compra cotada em BRL e desconto
# real; validade sai do EndDate da disponibilidade quando informado.

XBOX_OFERTAS_URL = (
    "https://www.microsoft.com/pt-br/store/deals/games/xbox"
    "?skipitems={offset}"
)
XBOX_CATALOGO_URL = (
    "https://displaycatalog.mp.microsoft.com/v7.0/products"
    "?bigIds={ids}&market=BR&languages=pt-br"
)
XBOX_LIMITE = 300
XBOX_PAGINAS_MAX = 10  # 50 cards por página da lista de ofertas


def _pagina_xbox(offset: int) -> list[dict]:
    pedido = urllib.request.Request(
        XBOX_OFERTAS_URL.format(offset=offset),
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html",
            "Accept-Language": "pt-BR",
        },
    )
    with urllib.request.urlopen(pedido, timeout=30) as resposta:
        html = resposta.read().decode("utf-8", "replace")
    achado = re.search(r"window\.__List__=(\{.*?\})\s*;?\s*</script>", html, re.S)
    if not achado:
        raise RuntimeError("lista de ofertas Xbox sem JSON embutido")
    dados = json.loads(achado.group(1))
    return dados.get("cards") or []


def _preco_xbox(produto: dict, agora: datetime) -> dict | None:
    """Disponibilidade de compra em BRL com desconto, se existir."""
    melhor = None
    for sku in produto.get("DisplaySkuAvailabilities") or []:
        for disp in (sku or {}).get("Availabilities") or []:
            if "Purchase" not in (disp.get("Actions") or []):
                continue
            preco = ((disp.get("OrderManagementData") or {}).get("Price") or {})
            try:
                final = float(preco["ListPrice"]); antigo = float(preco["MSRP"])
            except (KeyError, TypeError, ValueError):
                continue
            if preco.get("CurrencyCode") != "BRL" or final <= 0 or antigo <= final:
                continue
            fim = None
            bruto_fim = ((disp.get("Conditions") or {}).get("EndDate") or "")
            try:
                fim_dt = datetime.fromisoformat(
                    str(bruto_fim).replace("Z", "+00:00"))
                if agora < fim_dt < datetime(9000, 1, 1, tzinfo=timezone.utc):
                    fim = fim_dt.date().isoformat()
                elif fim_dt <= agora:
                    continue  # oferta já acabou na fonte
            except ValueError:
                fim = None
            candidato = {"preco_final": final, "preco_inicial": antigo,
                         "validade": fim}
            if melhor is None or final < melhor["preco_final"]:
                melhor = candidato
    return melhor


def coletar_xbox(buscar_pagina=_pagina_xbox, buscar=buscar_json,
                 dormir=time.sleep, limite=XBOX_LIMITE):
    candidatos: dict[str, dict] = {}
    for pagina in range(XBOX_PAGINAS_MAX):
        if len(candidatos) >= limite + 100:  # folga p/ filtrar add-on etc.
            break
        try:
            cards = buscar_pagina(pagina * 50)
        except Exception:
            break
        if not cards:
            break
        for card in cards:
            if not isinstance(card, dict) or card.get("preOrder"):
                continue
            pid = str(card.get("productId") or "").strip().upper()
            titulo = str(card.get("title") or "").strip()
            if pid and titulo and pid not in candidatos:
                candidatos[pid] = card
        dormir(0.3)  # a lista é página HTML: respiro maior entre páginas
    if not candidatos:
        return []
    agora = datetime.now(timezone.utc)
    itens = []
    ids = list(candidatos)
    for i in range(0, len(ids), 25):
        lote = ids[i:i + 25]
        try:
            dados = buscar(XBOX_CATALOGO_URL.format(ids=",".join(lote)))
        except Exception:
            continue
        for produto in (dados.get("Products") or []) if isinstance(dados, dict) else []:
            if not isinstance(produto, dict) or produto.get("ProductType") != "Game":
                continue  # add-on/consumível não é jogo em oferta
            pid = str(produto.get("ProductId") or "").upper()
            card = candidatos.get(pid) or {}
            preco = _preco_xbox(produto, agora)
            if not preco:
                continue
            desconto = round(
                (1 - preco["preco_final"] / preco["preco_inicial"]) * 100)
            if not (0 < desconto < 100):
                continue
            localizado = (produto.get("LocalizedProperties") or [{}])[0]
            capas = {}
            for imagem in localizado.get("Images") or []:
                if isinstance(imagem, dict) and imagem.get("Uri"):
                    uri = imagem["Uri"]
                    capas.setdefault(
                        imagem.get("ImagePurpose"),
                        "https:" + uri if uri.startswith("//") else uri)
            imagem_card = (card.get("image") or {}).get("uri")
            itens.append({
                "id": pid,
                "nome": str(localizado.get("ProductTitle")
                            or card.get("title") or "").strip(),
                "preco_final": preco["preco_final"],
                "preco_inicial": preco["preco_inicial"],
                "desconto_pct": desconto,
                "imagem": (capas.get("Poster") or capas.get("BoxArt")
                           or imagem_card),
                "imagem_reserva": imagem_card or capas.get("TitledHeroArt"),
                "link": card.get("pdpUri") or (
                    "https://www.microsoft.com/pt-br/p/x/" + pid.lower()),
                "validade": preco["validade"],
                "generos": normalizar_generos(
                    [(produto.get("Properties") or {}).get("Category")]),
            })
        dormir(0.15)
    # Mesmo título em edições/versões repetidas: fica o menor preço.
    por_titulo: dict[str, dict] = {}
    for item in itens:
        if not item["nome"]:
            continue
        chave = _chave_oferta_titulo(item["nome"])
        atual = por_titulo.get(chave)
        if atual is None or item["preco_final"] < atual["preco_final"]:
            por_titulo[chave] = item
    itens = sorted(
        por_titulo.values(), key=lambda i: (-i["desconto_pct"], i["preco_final"]))
    return itens[:limite]


def converter_xbox(itens, conferido_em):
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
                "plataforma": "Xbox", "loja": "Xbox Store",
                "preco_novo": preco,
                "preco_antigo": antigo if antigo > preco else None,
                "desconto_pct": desconto, "historico": False,
                "conferido_em": conferido_em.isoformat(),
                "validade": item.get("validade"),
                "link": item.get("link"),
                "fonte": "Xbox Store API", "moeda": "BRL",
                "imagem": item.get("imagem"),
                "imagem_reserva": item.get("imagem_reserva"),
                "generos": item.get("generos") or [],
            }))
        except OfertaInvalida:
            continue
    return ofertas


def atualizar_cache_xbox(raiz, buscar_pagina=_pagina_xbox, buscar=buscar_json):
    itens = coletar_xbox(buscar_pagina, buscar)
    if not itens:
        raise RuntimeError("Xbox Store não retornou oferta confirmada em BRL")
    cache = raiz / "data" / "cache" / "xbox.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    agora = datetime.now(timezone.utc)
    cache.write_text(json.dumps(
        {"coletado_em": agora.isoformat(), "itens": itens},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return converter_xbox(itens, agora.date())


def ofertas_xbox_cache(raiz):
    return _ofertas_cache(raiz, "xbox", converter_xbox)


def ofertas_xbox(raiz, buscar_pagina=_pagina_xbox, buscar=buscar_json):
    try:
        return atualizar_cache_xbox(raiz, buscar_pagina, buscar)
    except Exception:
        return ofertas_xbox_cache(raiz)


# ------------------------------------------------- Físicos (KaBuM)
# Catálogo público do site da KaBuM, sem login. Categorias amplas com
# classificação pelo `menu` de cada produto; páginas de 100 por
# relevância (most_searched), pausa entre chamadas.
KABUM_URL = (
    "https://servicespub.prod.api.aws.grupokabum.com.br/catalog/v2/"
    "products-by-category/{categoria}?page_number={pagina}"
    "&page_size=100&sort=most_searched"
)
KABUM_CATEGORIAS = (  # (slug na API, páginas)
    ("gamer", 2),         # console, controle, jogo físico, acessório
    ("perifericos", 2),   # mouse, teclado, headset, mousepad, streamer
    ("computadores", 1),  # monitor (menu Computadores/Monitores)
    ("cadeiras", 1),      # cadeira gamer
    ("hardware", 1),      # SSD
)
KABUM_DESCONTO_MIN = 5  # % no Pix pra entrar como promoção
KABUM_TETO_CATEGORIA = {
    "Console": 8, "Controle": 10, "Jogo físico": 16, "Acessório": 8,
    "SSD": 8, "Mouse": 10, "Teclado": 10, "Headset": 10, "Monitor": 8,
    "Cadeira": 6, "Mousepad": 6, "Webcam/Microfone": 6,
}


def _classificar_kabum(menu: str) -> tuple[str, str] | None:
    """(categoria, plataforma) a partir do menu que a KaBuM informa."""
    partes = [p.strip() for p in (menu or "").split("/") if p.strip()]
    if len(partes) < 2:
        return None
    topo, segundo = partes[0], partes[1]
    if topo == "Games":
        plataforma = {"Playstation": "PlayStation", "Nintendo": "Nintendo",
                      "Xbox": "Xbox"}.get(segundo, "PC")
        resto = " ".join(partes[1:]).lower()
        if "console" in resto:
            return "Console", plataforma
        if "controle" in resto or "joystick" in resto:
            return "Controle", plataforma
        if "jogo" in resto:
            return "Jogo físico", plataforma
        if "acessório" in resto or "simulador" in resto:
            return "Acessório", plataforma
        return None
    if topo == "Periféricos":
        mapa = {
            "Mouse Gamer": "Mouse", "Teclado Gamer": "Teclado",
            "Headset Gamer": "Headset", "Headsets": "Headset",
            "Mouse Pad": "Mousepad", "Webcam e Videoconferência": "Webcam/Microfone",
        }
        if segundo in mapa:
            return mapa[segundo], "PC"
        if segundo == "Streamer" and "microfone" in " ".join(partes).lower():
            return "Webcam/Microfone", "PC"
        if segundo == "Teclado e Mouse":
            resto = " ".join(partes[2:]).lower()
            if "mouse" in resto and "teclado" not in resto:
                return "Mouse", "PC"
            if "teclado" in resto and "mouse" not in resto:
                return "Teclado", "PC"
        return None
    if segundo == "Monitores":
        return "Monitor", "PC"
    if "Cadeiras" in segundo:
        return "Cadeira", "PC"
    if topo == "Hardware" and segundo == "SSD":
        return "SSD", "PC"
    return None


def _item_kabum(bruto: dict) -> dict | None:
    """Produto da KaBuM -> dict de ItemFisico, ou None se não é promo."""
    atributos = bruto.get("attributes") or {}
    if not atributos.get("available") or atributos.get("is_pre_order"):
        return None
    if atributos.get("is_openbox"):
        return None
    estoque = atributos.get("stock")
    if isinstance(estoque, (int, float)) and estoque <= 0:
        return None
    preco = atributos.get("price_with_discount")
    cheio = atributos.get("price")
    if not isinstance(preco, (int, float)) or preco <= 0:
        return None
    if not isinstance(cheio, (int, float)) or cheio <= preco:
        return None
    desconto = round((1 - preco / cheio) * 100)
    if desconto < KABUM_DESCONTO_MIN:
        return None
    titulo = str(atributos.get("title") or "").strip()
    slug = str(atributos.get("product_link") or "").strip()
    if not titulo or not slug or not bruto.get("id"):
        return None
    classificacao = _classificar_kabum(str(atributos.get("menu") or ""))
    if classificacao is None:
        return None
    categoria, plataforma = classificacao
    # A KaBuM arquiva DualSense na prateleira de consoles: título manda.
    if titulo.lower().startswith("controle"):
        categoria = "Controle"
    if categoria == "Acessório" and titulo.lower().startswith("suporte"):
        return None
    fotos = (atributos.get("photos") or {}).get("g") or atributos.get("images") or []
    imagem = fotos[0] if fotos and str(fotos[0]).startswith("http") else None
    if not imagem:
        return None
    return {
        "titulo": titulo,
        "categoria": categoria,
        "plataforma": plataforma,
        "loja": "KaBuM",
        "preco_novo": float(preco),
        "preco_antigo": float(cheio),
        "desconto_pct": desconto,
        "link": f"https://www.kabum.com.br/produto/{bruto['id']}/{slug}",
        "imagem": imagem,
        "nota": "Preço no Pix na KaBuM; no cartão sai o valor riscado.",
        "fonte": "Catálogo público da KaBuM",
    }


def coletar_kabum(buscar=buscar_json, dormir=time.sleep) -> list[dict]:
    """Varre as categorias e devolve os itens já classificados/tetados."""
    por_categoria: dict[str, list[dict]] = {}
    vistos: set[str] = set()
    for slug, paginas in KABUM_CATEGORIAS:
        for pagina in range(1, paginas + 1):
            dados = buscar(KABUM_URL.format(categoria=slug, pagina=pagina))
            for bruto in (dados or {}).get("data") or []:
                item = _item_kabum(bruto)
                if item is None:
                    continue
                chave = item["link"]
                if chave in vistos:
                    continue
                vistos.add(chave)
                por_categoria.setdefault(item["categoria"], []).append(item)
            dormir(1)  # rate limit respeitoso entre páginas
    itens: list[dict] = []
    for categoria, teto in KABUM_TETO_CATEGORIA.items():
        candidatos = por_categoria.get(categoria, [])
        # Maior desconto primeiro; empate fica com o mais barato.
        candidatos.sort(key=lambda i: (-i["desconto_pct"], i["preco_novo"]))
        itens.extend(candidatos[:teto])
    return itens


def converter_kabum(itens, conferido_em: date) -> list[ItemFisico]:
    resultado = []
    for item in itens or []:
        try:
            resultado.append(ItemFisico.de_dict(
                {**item, "conferido_em": conferido_em.isoformat()}))
        except OfertaInvalida:
            continue
    return resultado


def atualizar_cache_fisicos_auto(raiz, buscar=buscar_json, dormir=time.sleep):
    itens = coletar_kabum(buscar, dormir)
    if not itens:
        raise RuntimeError("KaBuM não retornou promoção física confirmada")
    cache = raiz / "data" / "cache" / "fisicos-auto.json"
    cache.parent.mkdir(parents=True, exist_ok=True)
    agora = datetime.now(timezone.utc)
    cache.write_text(json.dumps(
        {"coletado_em": agora.isoformat(), "fonte": "KaBuM", "itens": itens},
        ensure_ascii=False, indent=1), encoding="utf-8")
    return converter_kabum(itens, agora.date())


def fisicos_auto_cache(raiz) -> list[ItemFisico]:
    """Lê o cache commitado (build offline); data do card = coleta."""
    cache = raiz / "data" / "cache" / "fisicos-auto.json"
    if not cache.exists():
        return []
    try:
        dados = json.loads(cache.read_text(encoding="utf-8"))
        coletado = datetime.fromisoformat(dados["coletado_em"]).date()
    except (ValueError, KeyError, TypeError):
        return []
    return converter_kabum(dados.get("itens") or [], coletado)


def fisicos_auto(raiz, buscar=buscar_json, dormir=time.sleep):
    """Atualiza da KaBuM; sem rede/bloqueio, cai pro último cache."""
    try:
        return atualizar_cache_fisicos_auto(raiz, buscar, dormir)
    except Exception:
        return fisicos_auto_cache(raiz)


def mesclar_fisicos(curados: list[ItemFisico],
                    automaticos: list[ItemFisico]) -> list[ItemFisico]:
    """Automático manda; curado só fica se tiver link de produto real.

    Card de busca genérica sai quando há promoção real pra mostrar —
    ninguém clica pra buscar. Sem coleta nenhuma, a curadoria volta
    inteira como fallback.
    """
    if not automaticos:
        return list(curados)
    titulos = {i.titulo.lower() for i in automaticos}
    extras = [i for i in curados
              if not i.eh_busca and i.titulo.lower() not in titulos]
    return list(automaticos) + extras


def main() -> int:
    parser = argparse.ArgumentParser(description="Atualiza caches das fontes")
    parser.add_argument("--atualizar-steam", action="store_true",
                        help="coleta promoções da Steam BR p/ data/cache/steam.json")
    parser.add_argument("--atualizar-gog", action="store_true",
                        help="coleta promoções da GOG em BRL p/ data/cache/gog.json")
    parser.add_argument("--atualizar-epic", action="store_true",
                        help="coleta promoções da Epic em BRL p/ data/cache/epic.json")
    parser.add_argument("--atualizar-eshop", action="store_true",
                        help="coleta promoções da eShop BR p/ data/cache/eshop.json")
    parser.add_argument("--atualizar-playstation", action="store_true",
                        help="coleta promoções da PS Store BR p/ data/cache/playstation.json")
    parser.add_argument("--atualizar-xbox", action="store_true",
                        help="coleta promoções da Xbox Store BR p/ data/cache/xbox.json")
    parser.add_argument("--atualizar-fisicos", action="store_true",
                        help="coleta físicos/hardware/periféricos da KaBuM p/ data/cache/fisicos-auto.json")
    parser.add_argument("--atualizar-tudo", action="store_true",
                        help="Steam + GOG + Epic + eShop + PlayStation + Xbox + físicos KaBuM")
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
    if args.atualizar_eshop or args.atualizar_tudo:
        print(f"eShop: {len(atualizar_cache_eshop(raiz))} ofertas")
        fez = True
    if args.atualizar_playstation or args.atualizar_tudo:
        print(f"PlayStation: {len(atualizar_cache_playstation(raiz))} ofertas")
        fez = True
    if args.atualizar_xbox or args.atualizar_tudo:
        print(f"Xbox: {len(atualizar_cache_xbox(raiz))} ofertas")
        fez = True
    if args.atualizar_fisicos or args.atualizar_tudo:
        print(f"Físicos KaBuM: {len(atualizar_cache_fisicos_auto(raiz))} itens")
        fez = True
    if fez:
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
