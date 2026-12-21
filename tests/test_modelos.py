import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.modelos import (  # noqa: E402
    Oferta,
    OfertaInvalida,
    aplicar_afiliado,
    carregar_cupons,
    carregar_ofertas,
    formatar_reais,
)

RAIZ = Path(__file__).resolve().parent.parent

BASE = {
    "titulo": "Jogo Teste",
    "plataforma": "PC",
    "loja": "Steam",
    "preco_novo": 10.0,
    "conferido_em": "2026-12-20",
}


def test_dados_reais_carregam():
    ofertas = carregar_ofertas(RAIZ / "data" / "ofertas.json")
    cupons = carregar_cupons(RAIZ / "data" / "cupons.json")
    assert len(ofertas) >= 10
    assert {o.plataforma for o in ofertas} <= {"Nintendo", "PlayStation", "Xbox", "PC"}
    assert cupons and cupons[0].codigo == "HOJETEM15"


def test_formatar_reais():
    assert formatar_reais(5.49) == "R$ 5,49"
    assert formatar_reais(4691.08) == "R$ 4.691,08"


def test_plataforma_invalida():
    with pytest.raises(OfertaInvalida):
        Oferta.de_dict({**BASE, "plataforma": "Atari"})


def test_sem_data_de_conferencia_rejeita():
    bruto = {k: v for k, v in BASE.items() if k != "conferido_em"}
    with pytest.raises(OfertaInvalida):
        Oferta.de_dict(bruto)


def test_desconto_inconsistente_rejeita():
    with pytest.raises(OfertaInvalida):
        Oferta.de_dict({**BASE, "preco_antigo": 100.0, "desconto_pct": 10})


def test_preco_antigo_menor_rejeita():
    with pytest.raises(OfertaInvalida):
        Oferta.de_dict({**BASE, "preco_antigo": 5.0})


def test_amazon_ganha_tag_so_com_url_real():
    url = aplicar_afiliado("https://www.amazon.com.br/dp/EXEMPLO", "Amazon")
    assert "tag=precohistoric-20" in url
    assert aplicar_afiliado(None, "Amazon") is None


def test_nuuvem_garante_utm_de_afiliado():
    url = aplicar_afiliado("https://www.nuuvem.com/br-pt/item/algum-jogo", "Nuuvem")
    assert "utm_source=afiliadosbf26" in url
    assert "utm_content=xpte5vj" in url


def test_outra_loja_nao_mexe_no_link():
    link = "https://store.steampowered.com/app/123"
    assert aplicar_afiliado(link, "Steam") == link


def test_link_invalido_rejeita():
    with pytest.raises(OfertaInvalida):
        aplicar_afiliado("javascript:alert(1)", "Steam")


def test_moeda_diferente_de_real_rejeita():
    with pytest.raises(OfertaInvalida):
        Oferta.de_dict({**BASE, "moeda": "USD"})
