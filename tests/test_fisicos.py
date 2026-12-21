import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.fontes import (  # noqa: E402
    coletar_kabum,
    converter_kabum,
    fisicos_auto_cache,
    mesclar_fisicos,
)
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


def _produto_kabum(**kw):
    atributos = {
        "title": "Controle Sem Fio Sony DualSense, PlayStation 5",
        "menu": "Games/Playstation/Consoles Playstation/Playstation 5",
        "available": True, "is_pre_order": False, "is_openbox": False,
        "stock": 10, "price": 499.0, "price_with_discount": 464.07,
        "product_link": "controle-dualsense",
        "photos": {"g": ["https://images.kabum.com.br/produtos/fotos/1/x_g.jpg"]},
    }
    atributos.update(kw.pop("atributos", {}))
    return {"id": kw.get("id", 1), "attributes": atributos}


def test_kabum_converte_produto_real_e_classifica():
    paginas = {
        "gamer": {"data": [_produto_kabum()]},
        "perifericos": {"data": [_produto_kabum(id=2, atributos={
            "title": "Mouse Gamer X", "menu": "Periféricos/Mouse Gamer/Sem Fio",
            "price": 200.0, "price_with_discount": 150.0,
            "product_link": "mouse-gamer-x"})]},
        "computadores": {"data": [_produto_kabum(id=3, atributos={
            "title": "Monitor Gamer 24", "menu": "Computadores/Monitores/24",
            "price": 1000.0, "price_with_discount": 850.0,
            "product_link": "monitor-gamer-24"})]},
        "cadeiras": {"data": []},
        "hardware": {"data": [_produto_kabum(id=4, atributos={
            "title": "SSD 1TB NVMe", "menu": "Hardware/SSD/SSD M.2",
            "price": 600.0, "price_with_discount": 510.0,
            "product_link": "ssd-1tb"})]},
    }

    def buscar(url):
        for slug, pagina in paginas.items():
            if f"/{slug}?" in url:
                return pagina if "page_number=1" in url else {"data": []}
        raise AssertionError(url)

    itens = coletar_kabum(buscar, dormir=lambda s: None)
    assert {i["categoria"] for i in itens} == {
        "Controle", "Mouse", "Monitor", "SSD"}
    dualsense = next(i for i in itens if i["categoria"] == "Controle")
    assert dualsense["plataforma"] == "PlayStation"
    assert dualsense["loja"] == "KaBuM"
    assert dualsense["link"] == "https://www.kabum.com.br/produto/1/controle-dualsense"
    assert dualsense["desconto_pct"] == 7
    convertidos = converter_kabum(itens, date(2026, 12, 21))
    assert len(convertidos) == 4
    assert all(i.preco_novo and i.imagem and not i.eh_busca
               for i in convertidos)


def test_kabum_fora_sem_desconto_pre_venda_e_indisponivel():
    sem_desconto = _produto_kabum(atributos={"price_with_discount": 490.0})
    pre_venda = _produto_kabum(id=2, atributos={"is_pre_order": True})
    indisponivel = _produto_kabum(id=3, atributos={"available": False})
    itens = coletar_kabum(
        lambda url: {"data": [sem_desconto, pre_venda, indisponivel]},
        dormir=lambda s: None)
    assert itens == []


def test_mesclar_fisicos_busca_sai_com_automatico():
    curados = carregar_fisicos(RAIZ / "data" / "fisicos.json")
    assert all(i.eh_busca for i in curados)
    automaticos = converter_kabum([{
        "titulo": "Mouse Gamer X", "categoria": "Mouse", "plataforma": "PC",
        "loja": "KaBuM", "preco_novo": 150.0, "preco_antigo": 200.0,
        "desconto_pct": 25, "link": "https://www.kabum.com.br/produto/2/x",
        "imagem": "https://images.kabum.com.br/x.jpg",
    }], date(2026, 12, 21))
    assert mesclar_fisicos(curados, automaticos) == automaticos
    assert mesclar_fisicos(curados, []) == curados  # fallback offline


def test_pagina_fisicos_e_aba_na_home():
    gerar(RAIZ, hoje=date(2026, 12, 21))
    dist = RAIZ / "dist"
    assert (dist / "fisicos.html").exists()
    fisicos = (dist / "fisicos.html").read_text(encoding="utf-8")
    for trecho in [
        "Físicos e hardware",
        "KaBuM",
        "Ver na KaBuM",
        "Preço no Pix na KaBuM",
        "Catálogo público da KaBuM",
        "#publi",
        "Como associado da Amazon, eu ganho com compras qualificadas",
    ]:
        assert trecho in fisicos, trecho
    # Promoção real substitui card de busca genérica
    assert "Buscar na Amazon" not in fisicos
    assert "Ver preço na Amazon" not in fisicos
    assert "kabum.com.br/produto/" in fisicos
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
    for trecho in ["Periféricos", "KaBuM", "Ver na KaBuM", "#publi"]:
        assert trecho in pagina, trecho
    assert "Buscar na Amazon" not in pagina
    # Cache automático real: dezenas de itens com preço/foto/link direto
    automaticos = fisicos_auto_cache(RAIZ)
    assert len(automaticos) >= 40
    assert all(i.preco_novo and i.imagem and i.conferido_em
               and "kabum.com.br/produto/" in i.link_final
               for i in automaticos)
    home = (RAIZ / "dist" / "index.html").read_text(encoding="utf-8")
    assert 'data-aba="perifericos"' in home
    assert 'href="perifericos.html"' in home
