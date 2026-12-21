import json
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.fontes import (  # noqa: E402
    converter_cheapshark,
    converter_itad,
    mesclar,
    ofertas_cheapshark,
    ofertas_itad,
)
from src.modelos import Oferta  # noqa: E402

HOJE = date(2026, 12, 21)

# Fixture no formato real do CheapShark (preços como string, em USD).
CHEAPSHARK_FIXTURE = [
    {
        "title": "Jogo de PC em Promoção",
        "storeID": "1",
        "salePrice": "4.99",
        "normalPrice": "49.99",
        "savings": "90.020004",
        "dealID": "abc123%3D",
    },
    {"title": "Item Quebrado", "storeID": "1"},  # sem preço: é ignorado
    {
        "title": "Outro Jogo",
        "storeID": "999",
        "salePrice": "9.99",
        "normalPrice": "19.99",
        "savings": "50.025013",
        "dealID": "xyz",
    },
]

ITAD_FIXTURE = {
    "list": [
        {
            "title": "Jogo ITAD",
            "deal": {
                "price": {"amount": 12.5, "currency": "USD"},
                "regular": {"amount": 50.0},
                "cut": 75,
                "shop": {"name": "Steam"},
                "url": "https://store.steampowered.com/app/1",
            },
        }
    ]
}


def test_cheapshark_converte_em_usd_sem_fingir_real():
    ofertas = converter_cheapshark(CHEAPSHARK_FIXTURE, HOJE)
    assert len(ofertas) == 2
    primeira = ofertas[0]
    assert primeira.plataforma == "PC"
    assert primeira.loja == "Steam"
    assert primeira.moeda == "USD"
    assert primeira.preco_formatado == "US$ 4,99"
    assert primeira.desconto_pct == 90
    assert primeira.historico is True
    assert "cheapshark.com/redirect?dealID=" in primeira.link
    assert ofertas[1].loja == "Loja de PC"  # loja desconhecida não é inventada


def test_cheapshark_offline_usa_cache(tmp_path):
    cache = tmp_path / "data" / "cache"
    cache.mkdir(parents=True)
    (cache / "cheapshark.json").write_text(
        json.dumps({"coletado_em": "2026-12-20T00:00:00Z", "deals": CHEAPSHARK_FIXTURE}),
        encoding="utf-8",
    )

    def sem_rede(url):
        raise OSError("offline")

    ofertas = ofertas_cheapshark(tmp_path, HOJE, buscar=sem_rede)
    assert len(ofertas) == 2


def test_cheapshark_offline_sem_cache_retorna_vazio(tmp_path):
    def sem_rede(url):
        raise OSError("offline")

    assert ofertas_cheapshark(tmp_path, HOJE, buscar=sem_rede) == []


def test_cheapshark_online_grava_cache(tmp_path):
    ofertas = ofertas_cheapshark(tmp_path, HOJE, buscar=lambda url: CHEAPSHARK_FIXTURE)
    assert len(ofertas) == 2
    cache = json.loads((tmp_path / "data" / "cache" / "cheapshark.json").read_text())
    assert cache["deals"] == CHEAPSHARK_FIXTURE
    assert cache["coletado_em"]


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


def test_curadoria_vence_automatica_repetida():
    curada = Oferta.de_dict(
        {
            "titulo": "Jogo de PC em Promoção",
            "plataforma": "PC",
            "loja": "Steam",
            "preco_novo": 24.99,
            "conferido_em": "2026-12-21",
        }
    )
    automaticas = converter_cheapshark(CHEAPSHARK_FIXTURE, HOJE)
    resultado = mesclar([curada], automaticas)
    titulos = [o.titulo for o in resultado]
    assert titulos.count("Jogo de PC em Promoção") == 1
    assert resultado[0].preco_novo == 24.99  # ficou a curada, em reais
    assert "Outro Jogo" in titulos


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
    assert "capsule_616x353" in hades.imagem and hades.imagem_reserva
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
