import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.gerador import gerar  # noqa: E402
from src.modelos import ItemFisico, OfertaInvalida, carregar_fisicos  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent


def test_fisicos_reais_carregam_com_afiliado():
    itens = carregar_fisicos(RAIZ / "data" / "fisicos.json")
    assert len(itens) >= 10
    titulos = " | ".join(i.titulo for i in itens)
    for esperado in ["PS5 Slim", "Nintendo Switch 2", "DualSense", "Xbox"]:
        assert esperado in titulos, esperado
    # Todo botão é Amazon com minha tag; nenhum ASIN inventado
    for item in itens:
        assert "amazon.com.br" in item.link_final
        assert "tag=precohistoric-20" in item.link_final
        assert "/dp/" not in item.link_final
    # Preço só onde foi conferido (PS5, 19/12); resto é "ver preço"
    com_preco = [i for i in itens if i.preco_novo]
    assert com_preco and all(i.conferido_em for i in com_preco)
    ps5 = next(i for i in itens if i.titulo.startswith("PS5 Slim"))
    assert ps5.preco_formatado == "R$ 4.691,08"
    assert ps5.conferido_em == date(2026, 12, 19)


def test_busca_amazon_rotulada_e_sem_preco():
    item = ItemFisico.de_dict(
        {
            "titulo": "Console X",
            "categoria": "Console",
            "plataforma": "Xbox",
            "busca": "console x",
        }
    )
    assert item.eh_busca
    assert item.link_final.startswith("https://www.amazon.com.br/s?k=console+x")
    assert "tag=precohistoric-20" in item.link_final
    assert item.preco_formatado is None


def test_preco_sem_data_rejeita():
    with pytest.raises(OfertaInvalida):
        ItemFisico.de_dict(
            {
                "titulo": "Console X",
                "categoria": "Console",
                "plataforma": "Xbox",
                "preco_novo": 1000,
                "busca": "console x",
            }
        )


def test_categoria_invalida_e_sem_link_rejeitam():
    with pytest.raises(OfertaInvalida):
        ItemFisico.de_dict(
            {"titulo": "X", "categoria": "TV", "plataforma": "PC", "busca": "x"}
        )
    with pytest.raises(OfertaInvalida):
        ItemFisico.de_dict(
            {"titulo": "X", "categoria": "Console", "plataforma": "PC"}
        )


def test_pagina_fisicos_e_aba_na_home():
    gerar(RAIZ, hoje=date(2026, 12, 21))
    dist = RAIZ / "dist"
    assert (dist / "fisicos.html").exists()
    fisicos = (dist / "fisicos.html").read_text(encoding="utf-8")
    for trecho in [
        "Físicos e hardware",
        "PS5 Slim",
        "Nintendo Switch 2",
        "DualSense",
        "Ver preço na Amazon",
        "Buscar na Amazon",
        "tag=precohistoric-20",
        "#publi",
        "Como associado da Amazon, eu ganho com compras qualificadas",
    ]:
        assert trecho in fisicos, trecho
    home = (dist / "index.html").read_text(encoding="utf-8")
    assert 'data-aba="fisicos"' in home
    assert 'href="fisicos.html"' in home
    assert 'id="fisicos"' in home


def test_hover_expande_e_volta_capa():
    gerar(RAIZ, hoje=date(2026, 12, 21))
    css = (RAIZ / "dist" / "estilo.css").read_text(encoding="utf-8")
    assert ".card.expandido" in css
    assert "scale(1.13)" in css
    assert ".midia.tocando video { opacity: 1; }" in css
    assert "prefers-reduced-motion" in css
    app = (RAIZ / "dist" / "app.js").read_text(encoding="utf-8")
    assert 'classList.add("expandido")' in app
    assert 'classList.remove("expandido")' in app
    assert "mouseleave" in app and "video.pause()" in app
    assert "currentTime = 0" in app


def test_perifericos_carregam_e_tem_pagina():
    itens = carregar_fisicos(RAIZ / "data" / "perifericos.json")
    assert len(itens) >= 10
    categorias = {i.categoria for i in itens}
    for esperada in ["Mouse", "Teclado", "Headset", "Monitor", "Cadeira",
                     "Controle", "Mousepad", "Webcam/Microfone"]:
        assert esperada in categorias, esperada
    for item in itens:
        assert "tag=precohistoric-20" in item.link_final
        assert "/dp/" not in item.link_final  # nenhum ASIN inventado
        assert item.preco_novo is None  # sem conferência atual, sem preço
    gerar(RAIZ, hoje=date(2026, 12, 21))
    pagina = (RAIZ / "dist" / "perifericos.html").read_text(encoding="utf-8")
    for trecho in ["Periféricos", "Redragon King Pro", "TGT Sherman",
                   "Ver preço na Amazon", "#publi"]:
        assert trecho in pagina, trecho
    home = (RAIZ / "dist" / "index.html").read_text(encoding="utf-8")
    assert 'data-aba="perifericos"' in home
    assert 'href="perifericos.html"' in home
