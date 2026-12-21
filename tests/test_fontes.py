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
    assert sum("appdetails" in u for u in chamadas) == 1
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
