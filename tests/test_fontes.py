import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.fontes import converter_itad, mesclar, ofertas_itad  # noqa: E402
from src.modelos import Oferta  # noqa: E402

HOJE = date(2026, 12, 21)

ITAD_FIXTURE = {
    "list": [
        {
            "title": "Jogo ITAD",
            "deal": {
                "price": {"amount": 12.5, "currency": "BRL"},
                "regular": {"amount": 50.0},
                "cut": 75,
                "shop": {"name": "Steam"},
                "url": "https://store.steampowered.com/app/1",
            },
        }
    ]
}


def test_itad_sem_chave_fica_desligado(monkeypatch):
    monkeypatch.delenv("ITAD_API_KEY", raising=False)
    chamou = []
    resultado = ofertas_itad(HOJE, buscar=lambda url: chamou.append(url))
    assert resultado == []
    assert chamou == []  # nem tenta chamar a API


def test_itad_converte_fixture():
    ofertas = converter_itad(ITAD_FIXTURE, HOJE)
    assert len(ofertas) == 1
    assert ofertas[0].titulo == "Jogo ITAD"
    assert ofertas[0].desconto_pct == 75
    assert ofertas[0].fonte == "IsThereAnyDeal API"


# Fixture no formato real da Steam BR (centavos, moeda BRL).
STEAM_CATEGORIAS_FIXTURE = {
    "specials": {
        "items": [
            {
                "id": 1091500,
                "name": "Cyberpunk 2077",
                "discount_percent": 70,
                "original_price": 19990,
                "final_price": 5997,
                "currency": "BRL",
                "large_capsule_image": "https://cdn.steam/capsule_616x353.jpg",
                "small_capsule_image": "https://cdn.steam/capsule_184x69.jpg",
                "discount_expiration": 1799085600,
            }
        ]
    }
}
STEAM_BUSCA_FIXTURE = {
    "items": [
        {
            "name": "Hades™",
            "logo": "https://shared.steamstatic.com/store_item_assets/steam/apps/1145360/capsule_sm_120.jpg",
        },
        {  # já veio da vitrine: não duplica nem reconsulta preço
            "name": "Cyberpunk 2077",
            "logo": "https://shared.steamstatic.com/store_item_assets/steam/apps/1091500/capsule_sm_120.jpg",
        },
        {  # preço não confirmado pela Steam: fica fora
            "name": "Jogo Sem Preço",
            "logo": "https://shared.steamstatic.com/store_item_assets/steam/apps/999999/capsule_sm_120.jpg",
        },
    ]
}


def _buscar_steam_fixture(url):
    if "featuredcategories" in url:
        return STEAM_CATEGORIAS_FIXTURE
    if "search/results" in url:
        return STEAM_BUSCA_FIXTURE
    if "appids=1145360" in url:
        return {
            "1145360": {
                "success": True,
                "data": {
                    "header_image": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1145360/header.jpg?t=1",
                    "price_overview": {
                        "currency": "BRL",
                        "initial": 7399,
                        "final": 1849,
                        "discount_percent": 75,
                    }
                },
            }
        }
    raise OSError("sem preço confirmado")


def test_steam_coleta_vitrine_e_busca_em_reais():
    from src.fontes import coletar_steam, converter_steam

    itens = coletar_steam(buscar=_buscar_steam_fixture)
    assert [i["nome"] for i in itens] == ["Hades™", "Cyberpunk 2077"]
    ofertas = converter_steam(itens, HOJE)
    hades, cyber = ofertas
    assert hades.moeda == "BRL" and hades.preco_formatado == "R$ 18,49"
    assert hades.loja == "Steam" and hades.fonte == "Steam API"
    assert hades.link == "https://store.steampowered.com/app/1145360/"
    assert hades.imagem.endswith("header.jpg") and hades.imagem_reserva.endswith("capsule_sm_120.jpg")  # capa grande + logo oficial de reserva
    assert hades.historico is False  # histórico da Steam eu não conheço
    assert cyber.validade is not None  # prazo veio da própria Steam


def test_steam_cache_offline_usa_data_da_coleta(tmp_path):
    from src.fontes import atualizar_cache_steam, ofertas_steam_cache

    ofertas = atualizar_cache_steam(tmp_path, buscar=_buscar_steam_fixture)
    assert len(ofertas) == 2
    cache = json.loads((tmp_path / "data/cache/steam.json").read_text())
    assert cache["coletado_em"] and len(cache["itens"]) == 2
    do_cache = ofertas_steam_cache(tmp_path)
    assert len(do_cache) == 2
    assert do_cache[0].conferido_em.isoformat() == cache["coletado_em"][:10]


def test_steam_sem_rede_cai_pro_cache(tmp_path):
    from src.fontes import atualizar_cache_steam, ofertas_steam

    atualizar_cache_steam(tmp_path, buscar=_buscar_steam_fixture)

    def sem_rede(url):
        raise OSError("offline")

    assert len(ofertas_steam(tmp_path, buscar=sem_rede)) == 2


def test_mesclar_dedupe_titulo_loja_mas_mantem_outra_loja():
    from src.fontes import coletar_steam, converter_steam

    steam = converter_steam(coletar_steam(buscar=_buscar_steam_fixture), HOJE)
    curadas = [
        Oferta.de_dict(
            {
                "titulo": "Hades",
                "plataforma": "PC",
                "loja": "Steam",
                "preco_novo": 18.49,
                "conferido_em": "2026-12-21",
            }
        ),
        Oferta.de_dict(
            {
                "titulo": "Cyberpunk 2077",
                "plataforma": "PC",
                "loja": "Nuuvem",
                "preco_novo": 59.97,
                "conferido_em": "2026-12-21",
            }
        ),
    ]
    resultado = mesclar(curadas, steam)
    pares = {(o.titulo, o.loja) for o in resultado}
    assert ("Hades", "Steam") in pares and ("Hades™", "Steam") not in pares
    # Mesmo jogo, lojas diferentes: os dois ficam pra comparar.
    assert ("Cyberpunk 2077", "Nuuvem") in pares
    assert ("Cyberpunk 2077", "Steam") in pares


def test_itad_em_dolar_fica_fora():
    fixture = json.loads(json.dumps(ITAD_FIXTURE))
    fixture["list"][0]["deal"]["price"]["currency"] = "USD"
    assert converter_itad(fixture, HOJE) == []  # site só em reais


def test_steam_pagina_busca_e_confirma_em_lote():
    from src.fontes import coletar_steam

    paginas = {0: [1, 2], 50: [3], 100: [3]}  # última repete: para
    chamadas = []

    def buscar(url):
        chamadas.append(url)
        if "featuredcategories" in url:
            return {"specials": {"items": []}}
        if "search/results" in url:
            start = int(url.split("start=")[1].split("&")[0])
            return {"items": [
                {"name": f"Jogo {i}",
                 "logo": f"https://cdn.steam/apps/{i}/capsule_sm_120.jpg"}
                for i in paginas.get(start, [])]}
        if "appdetails" in url:
            ids = url.split("appids=")[1].split("&")[0].split(",")
            return {i: {"success": True, "data": {"price_overview": {
                "currency": "BRL", "initial": 10000, "final": 2500,
                "discount_percent": 75}}} for i in ids}
        raise OSError(url)

    itens = coletar_steam(buscar=buscar, dormir=lambda _: None)
    assert [i["appid"] for i in itens] == [1, 2, 3]
    # Preço confirmado em UMA chamada em lote, não uma por jogo
    assert sum("filters=price_overview" in u for u in chamadas) == 1
    assert itens[0]["imagem"].endswith("header.jpg")
    assert itens[0]["imagem_reserva"].endswith("capsule_sm_120.jpg")


GOG_FIXTURE = {"products": [
    {"id": "1", "title": "Jogo GOG", "storeLink": "https://www.gog.com/en/game/jogo",
     "coverHorizontal": "https://images.gog/capa.png",
     "price": {"discount": "-80%",
               "finalMoney": {"amount": "9.99", "currency": "BRL"},
               "baseMoney": {"amount": "49.95", "currency": "BRL"}}},
    {"id": "2", "title": "Jogo Dólar", "storeLink": "https://www.gog.com/en/game/usd",
     "price": {"discount": "-50%",
               "finalMoney": {"amount": "5.00", "currency": "USD"},
               "baseMoney": {"amount": "10.00", "currency": "USD"}}},
]}


def test_gog_so_entra_brl_com_cache(tmp_path):
    from src.fontes import atualizar_cache_gog, coletar_gog, ofertas_gog_cache

    paginas = iter([GOG_FIXTURE, {"products": []}])
    itens = coletar_gog(buscar=lambda url: next(paginas), dormir=lambda _: None)
    assert [i["nome"] for i in itens] == ["Jogo GOG"]  # dólar fora
    ofertas = atualizar_cache_gog(
        tmp_path, buscar=lambda url: GOG_FIXTURE if "page=1" in url else {"products": []})
    assert len(ofertas) == 1
    assert ofertas[0].loja == "GOG" and ofertas[0].fonte == "GOG API"
    assert ofertas[0].preco_formatado == "R$ 9,99"
    assert len(ofertas_gog_cache(tmp_path)) == 1


def test_epic_so_oferta_paga_em_brl():
    from src.fontes import coletar_epic, converter_epic

    fixture = {"data": {"Catalog": {"searchStore": {"elements": [
        {"title": "Pago", "productSlug": "pago", "keyImages": [],
         "price": {"totalPrice": {"discountPrice": 1999, "originalPrice": 9995,
                                  "currencyCode": "BRL"}}},
        {"title": "Grátis", "productSlug": "gratis", "keyImages": [],
         "price": {"totalPrice": {"discountPrice": 0, "originalPrice": 0,
                                  "currencyCode": "BRL"}}},
        {"title": "Dólar", "productSlug": "usd", "keyImages": [],
         "price": {"totalPrice": {"discountPrice": 500, "originalPrice": 1000,
                                  "currencyCode": "USD"}}},
    ]}}}}
    itens = coletar_epic(buscar=lambda url: fixture)
    ofertas = converter_epic(itens, HOJE)
    assert [o.titulo for o in ofertas] == ["Pago"]
    assert ofertas[0].loja == "Epic Games Store"
    assert ofertas[0].link == "https://store.epicgames.com/pt-BR/p/pago"


def test_eshop_catalogo_algolia_preco_confirmado_na_nintendo():
    from src.fontes import coletar_eshop, converter_eshop

    hit = {
        "title": "Jogo Switch", "nsuid": "70010000000001",
        "url": "/pt-br/store/products/jogo-switch/",
        "platform": "Nintendo Switch",
        "productImageSquare": "https://assets.nintendo.com/capa.jpg",
        "gameGenreLabels": ["RPG", "Ação"], "editions": ["Digital"],
        "isOnlyDlc": False, "dlcType": None, "popularityRank": 10,
    }
    dlc = dict(hit, title="DLC", nsuid="70050000000002", isOnlyDlc=True)
    sem_desconto = dict(hit, title="Cheio", nsuid="70010000000003")

    def algolia(corpo):
        assert "deals:Ofertas" in corpo["facetFilters"]
        return {"hits": [hit, dlc, sem_desconto]}

    def precos(url):
        assert "country=BR" in url and "lang=pt" in url
        return {"prices": [
            {"title_id": 70010000000001, "sales_status": "onsale",
             "regular_price": {"currency": "BRL", "raw_value": "100"},
             "discount_price": {"currency": "BRL", "raw_value": "25",
                                "end_datetime": "2099-01-01T00:00:00Z"}},
            {"title_id": 70010000000003, "sales_status": "onsale",
             "regular_price": {"currency": "BRL", "raw_value": "50"},
             "discount_price": None},
        ]}

    itens = coletar_eshop(algolia, precos, dormir=lambda _: None)
    assert [i["nome"] for i in itens] == ["Jogo Switch"]  # DLC e preço cheio fora
    ofertas = converter_eshop(itens, HOJE)
    assert ofertas[0].plataforma == "Nintendo"
    assert ofertas[0].loja == "eShop Brasil" and ofertas[0].fonte == "eShop API"
    assert ofertas[0].preco_formatado == "R$ 25,00"
    assert ofertas[0].desconto_pct == 75
    assert ofertas[0].generos == ("RPG", "Ação")
    assert ofertas[0].link.startswith("https://www.nintendo.com/pt-br/store/products/")


def test_generos_normalizados_das_fontes():
    from src.fontes import normalizar_generos

    assert normalizar_generos([{"description": "RPG"}, {"name": "Action"},
                               {"label": "Corrida"}, {"slug": "horror"},
                               {"slug": "platformer"}, "desconhecido"]) == [
        "RPG", "Ação", "Corrida", "Terror", "Plataforma"]


def _produto_ps(nome, pid, base, desconto, classificacao="FULL_GAME", **extra):
    preco = {
        "basePrice": base, "discountedPrice": desconto,
        "discountText": "-75%" if desconto != base else None,
        "isFree": False, "isExclusive": False, "isTiedToSubscription": False,
    }
    preco.update(extra)
    return {
        "id": pid, "name": nome, "platforms": ["PS4", "PS5"],
        "storeDisplayClassification": classificacao, "price": preco,
        "media": [
            {"type": "IMAGE", "role": "GAMEHUB_COVER_ART",
             "url": "https://image.api.playstation.com/capa.jpg"},
            {"type": "VIDEO", "role": "PREVIEW", "url": "https://x/v.mp4"},
        ],
    }


def test_playstation_grade_so_jogo_completo_em_reais_com_desconto():
    from src.fontes import coletar_playstation, converter_playstation

    produtos = [
        _produto_ps("Jogo PS", "UP1-PPSA1_00-JOGO", "R$200,00", "R$50,00"),
        # mesma versão PS4 mais cara: dedupe por título fica o menor preço
        _produto_ps("Jogo PS", "UP1-CUSA1_00-JOGO", "R$200,00", "R$60,00"),
        _produto_ps("Sem Desconto", "UP2", "R$100,00", "R$100,00"),
        _produto_ps("DLC", "UP3", "R$100,00", "R$25,00",
                    classificacao="ADD-ON_PACK"),
        _produto_ps("Só Plus", "UP4", "R$100,00", "R$25,00",
                    isTiedToSubscription=True),
        _produto_ps("Dólar", "UP5", "$59.99", "$14.99"),
    ]

    def pagina(offset, filtros, tamanho=100):
        if any(f.startswith("productGenres:") for f in filtros):
            if "productGenres:ACTION" in filtros:
                return {"products": [produtos[0]],
                        "pageInfo": {"isLast": True}}
            return {"products": [], "pageInfo": {"isLast": True}}
        assert "storeDisplayClassification:FULL_GAME" in filtros
        return {"products": produtos if offset == 0 else [],
                "pageInfo": {"isLast": True}}

    itens = coletar_playstation(pagina, dormir=lambda _: None)
    assert [i["nome"] for i in itens] == ["Jogo PS"]
    ofertas = converter_playstation(itens, HOJE)
    assert ofertas[0].plataforma == "PlayStation"
    assert ofertas[0].loja == "PS Store" and ofertas[0].fonte == "PS Store API"
    assert ofertas[0].preco_formatado == "R$ 50,00"
    assert ofertas[0].desconto_pct == 75
    assert ofertas[0].validade is None  # grade não informa validade
    assert ofertas[0].generos == ("Ação",)
    assert ofertas[0].link == (
        "https://store.playstation.com/pt-br/product/UP1-PPSA1_00-JOGO")


def test_playstation_cache_e_fallback_offline(tmp_path):
    from src.fontes import (
        atualizar_cache_playstation, ofertas_playstation,
        ofertas_playstation_cache,
    )

    def pagina(offset, filtros, tamanho=100):
        if any(f.startswith("productGenres:") for f in filtros):
            return {"products": [], "pageInfo": {"isLast": True}}
        return {"products": [_produto_ps("Jogo PS", "UP1", "R$100,00", "R$25,00")],
                "pageInfo": {"isLast": True}}

    assert len(atualizar_cache_playstation(tmp_path, pagina)) == 1
    assert len(ofertas_playstation_cache(tmp_path)) == 1

    def sem_rede(offset, filtros, tamanho=100):
        raise OSError("offline")

    assert len(ofertas_playstation(tmp_path, sem_rede)) == 1  # cai pro cache


def _produto_xbox(pid, tipo="Game", moeda="BRL", final=50.0, antigo=200.0,
                  fim="2099-01-07T09:59:59.0000000Z"):
    return {
        "ProductId": pid, "ProductType": tipo,
        "LocalizedProperties": [{
            "ProductTitle": f"Jogo {pid}",
            "Images": [{"ImagePurpose": "Poster",
                        "Uri": "//store-images.s-microsoft.com/capa.jpg"}],
        }],
        "Properties": {"Category": "Shooter"},
        "DisplaySkuAvailabilities": [{"Availabilities": [{
            "Actions": ["Details", "Purchase"],
            "Conditions": {"EndDate": fim},
            "OrderManagementData": {"Price": {
                "CurrencyCode": moeda, "ListPrice": final, "MSRP": antigo}},
        }]}],
    }


def test_xbox_lista_catalogo_preco_confirmado_em_brl():
    from src.fontes import coletar_xbox, converter_xbox

    cards = [
        {"productId": "9aaaa0000001", "title": "Jogo 9AAAA0000001",
         "preOrder": False,
         "pdpUri": "https://www.microsoft.com/pt-br/p/jogo/9aaaa0000001",
         "image": {"uri": "https://store-images.s-microsoft.com/card.jpg"}},
        {"productId": "9bbbb0000002", "title": "Pré-venda", "preOrder": True,
         "pdpUri": "https://www.microsoft.com/pt-br/p/pre/9bbbb0000002"},
        {"productId": "9cccc0000003", "title": "Add-on", "preOrder": False,
         "pdpUri": "https://www.microsoft.com/pt-br/p/addon/9cccc0000003"},
        {"productId": "9dddd0000004", "title": "Dólar", "preOrder": False,
         "pdpUri": "https://www.microsoft.com/pt-br/p/usd/9dddd0000004"},
    ]

    def pagina(offset):
        return cards if offset == 0 else []

    def catalogo(url):
        assert "market=BR" in url and "languages=pt-br" in url
        return {"Products": [
            _produto_xbox("9AAAA0000001"),
            _produto_xbox("9CCCC0000003", tipo="Durable"),
            _produto_xbox("9DDDD0000004", moeda="USD"),
        ]}

    itens = coletar_xbox(pagina, catalogo, dormir=lambda _: None)
    assert [i["nome"] for i in itens] == ["Jogo 9AAAA0000001"]
    ofertas = converter_xbox(itens, HOJE)
    assert ofertas[0].plataforma == "Xbox"
    assert ofertas[0].loja == "Xbox Store" and ofertas[0].fonte == "Xbox Store API"
    assert ofertas[0].preco_formatado == "R$ 50,00"
    assert ofertas[0].desconto_pct == 75
    assert ofertas[0].validade.isoformat() == "2099-01-07"  # EndDate da fonte
    assert ofertas[0].generos == ("Tiro",)
    assert ofertas[0].imagem == "https://store-images.s-microsoft.com/capa.jpg"


def test_xbox_cache_e_fallback_offline(tmp_path):
    from src.fontes import atualizar_cache_xbox, ofertas_xbox, ofertas_xbox_cache

    def pagina(offset):
        if offset:
            return []
        return [{"productId": "9aaaa0000001", "title": "Jogo",
                 "preOrder": False,
                 "pdpUri": "https://www.microsoft.com/pt-br/p/jogo/9aaaa0000001"}]

    def catalogo(url):
        return {"Products": [_produto_xbox("9AAAA0000001")]}

    assert len(atualizar_cache_xbox(tmp_path, pagina, catalogo)) == 1
    assert len(ofertas_xbox_cache(tmp_path)) == 1

    def sem_rede(offset):
        raise OSError("offline")

    assert len(ofertas_xbox(tmp_path, sem_rede, catalogo)) == 1
