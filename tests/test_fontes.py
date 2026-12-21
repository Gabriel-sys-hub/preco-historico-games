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
