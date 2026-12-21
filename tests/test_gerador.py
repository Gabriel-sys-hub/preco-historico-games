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
        'data-aba="Xbox"',  # aba existe mesmo sem oferta Xbox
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


def test_gera_areas_abas_e_midia():
    gerar(RAIZ, hoje=date(2026, 12, 21))
    dist = RAIZ / "dist"
    for pagina in ["index", "nintendo", "playstation", "xbox", "pc", "cupons"]:
        assert (dist / f"{pagina}.html").exists(), pagina
    home = (dist / "index.html").read_text(encoding="utf-8")
    # Mini abas na home + navegação pras áreas
    for trecho in [
        'role="tablist"',
        'data-aba="destaques"',
        'data-aba="Nintendo"',
        'data-aba="cupons"',
        'href="nintendo.html"',
        'href="playstation.html"',
        'href="xbox.html"',
        'href="pc.html"',
        'href="cupons.html"',
    ]:
        assert trecho in home, trecho
    # Cards com capa oficial e prévia de vídeo (cache, sem rede)
    assert 'class="midia' in home
    assert "data-video=" in home
    assert "movie480.mp4" in home
    assert 'loading="lazy"' in home
    # Fallback CSS pra jogo sem capa
    assert "arte-fallback" in home
    # Página de área só tem oferta da plataforma e link de volta
    nintendo = (dist / "nintendo.html").read_text(encoding="utf-8")
    assert 'data-plataforma="Nintendo"' in nintendo
    assert 'data-plataforma="PlayStation"' not in nintendo
    assert "Voltar pros destaques" in nintendo
    # Xbox sem oferta: página existe com grade vazia honesta
    xbox = (dist / "xbox.html").read_text(encoding="utf-8")
    assert "Ofertas Xbox" in xbox
    # Cupons têm página própria
    cupons = (dist / "cupons.html").read_text(encoding="utf-8")
    assert "HOJETEM15" in cupons
