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
    assert hades.imagem.endswith("header.jpg?t=1") and hades.imagem_reserva  # capa real da Steam, não URL montada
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
