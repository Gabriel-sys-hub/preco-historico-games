import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.gerador import gerar  # noqa: E402

RAIZ = Path(__file__).resolve().parent.parent


def test_gera_html_completo():
    saida = gerar(RAIZ, hoje=date(2026, 12, 21))
    html = saida.read_text(encoding="utf-8")
    # Estrutura e funcionalidades
    for trecho in [
        "Preço Histórico",
        'data-plataforma="Nintendo"',
        'data-plataforma="PlayStation"',
        'data-plataforma="PC"',
        'data-plataforma="Xbox"',  # botão de filtro existe mesmo sem oferta
        'id="busca"',
        'id="ordenar"',
        "HOJETEM15",
        "preço histórico",
    ]:
        assert trecho in html, trecho
    # Disclosure e canais
    assert "#publi" in html
    assert "Como associado da Amazon, eu ganho com compras qualificadas" in html
    assert "youtube.com/@PrecoHistoricoGames" in html
    assert "whatsapp.com/channel/0029Vb9aXzLJpe8pWdWawx3W" in html
    assert "instagram.com/precohistoricogames" in html
    # Afiliado Nuuvem oficial; nenhum link de afiliado de Mercado Livre
    assert "utm_source=afiliadosbf26" in html
    assert "mercadolivre" not in html.lower()
    # Assets copiados
    assert (RAIZ / "dist" / "estilo.css").exists()
    assert (RAIZ / "dist" / "app.js").exists()
