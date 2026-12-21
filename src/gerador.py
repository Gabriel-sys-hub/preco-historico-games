"""Gerador estático do Preço Histórico Games.

Uso:  python -m src.gerador          (offline: curadoria + cache Steam)
      python -m src.gerador --com-apis  (atualiza Steam/CheapShark/ITAD)
      python -m src.gerador --check  (só valida os dados, sem gerar)

Páginas: index.html (home com abas), nintendo.html, playstation.html,
xbox.html, pc.html e cupons.html. Capa/trailer vêm do cache commitado
(data/cache/midia.json, ver src/midia.py) — build nunca usa rede.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src.fontes import (
    mesclar,
    ofertas_cheapshark,
    ofertas_itad,
    ofertas_steam,
    ofertas_steam_cache,
)  # noqa: E402
from src.midia import carregar_cache  # noqa: E402
from src.modelos import PLATAFORMAS, Oferta, carregar_cupons, carregar_ofertas  # noqa: E402

LINKS = {
    "youtube": "https://www.youtube.com/@PrecoHistoricoGames",
    "whatsapp": "https://whatsapp.com/channel/0029Vb9aXzLJpe8pWdWawx3W",
    "instagram": "https://www.instagram.com/precohistoricogames/",
}

# Abas/áreas do site: (slug da página, rótulo, plataforma ou None)
AREAS = [
    ("index", "Destaques", None),
    ("nintendo", "Nintendo", "Nintendo"),
    ("playstation", "PlayStation", "PlayStation"),
    ("xbox", "Xbox", "Xbox"),
    ("pc", "PC", "PC"),
    ("cupons", "Cupons", None),
]


def aplicar_midia(ofertas: list[Oferta], raiz: Path) -> list[Oferta]:
    """Anexa capa/trailer do cache; oferta já com mídia no dado vence."""
    cache = carregar_cache(raiz)
    resultado = []
    for oferta in ofertas:
        midia = cache.get(oferta.titulo) or {}
        resultado.append(
            replace(
                oferta,
                imagem=oferta.imagem or midia.get("imagem"),
                video=oferta.video or midia.get("video"),
            )
        )
    return resultado


def gerar(raiz: Path = RAIZ, hoje: date | None = None, com_apis: bool = False) -> Path:
    ofertas = carregar_ofertas(raiz / "data" / "ofertas.json")
    if com_apis:
        # Atualiza as fontes de PC; sem rede, cada uma cai pro seu cache.
        # Steam (BRL) entra antes do CheapShark (USD): no título+loja
        # repetido, o preço em reais vence e o dólar nem aparece.
        automaticas = (
            ofertas_steam(raiz)
            + ofertas_cheapshark(raiz, hoje)
            + ofertas_itad(hoje)
        )
    else:
        # Build padrão/offline: dezenas de ofertas Steam do cache
        # commitado, sem rede e sem CheapShark em dólar poluindo a home.
        automaticas = ofertas_steam_cache(raiz)
    ofertas = mesclar(ofertas, automaticas)
    ofertas = aplicar_midia(ofertas, raiz)
    cupons = carregar_cupons(raiz / "data" / "cupons.json")
    # Maior desconto primeiro; sem desconto conhecido vai pro fim.
    ofertas.sort(key=lambda o: (-(o.desconto_pct or 0), o.preco_novo))
    env = Environment(
        loader=FileSystemLoader(raiz / "templates"),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("index.html.j2")
    dist = raiz / "dist"
    dist.mkdir(exist_ok=True)
    comum = {
        "cupons": cupons,
        "plataformas": PLATAFORMAS,
        "areas": AREAS,
        "links": LINKS,
        "gerado_em": (hoje or date.today()).strftime("%d/%m/%Y"),
        "total_ofertas": len(ofertas),
    }
    for slug, rotulo, plataforma in AREAS:
        da_area = (
            [o for o in ofertas if o.plataforma == plataforma]
            if plataforma
            else ofertas
        )
        html = template.render(
            ofertas=da_area,
            pagina=slug,
            rotulo_pagina=rotulo,
            plataforma_pagina=plataforma,
            **comum,
        )
        (dist / f"{slug}.html").write_text(html, encoding="utf-8")
    for asset in (raiz / "static").iterdir():
        if asset.is_file():
            shutil.copy2(asset, dist / asset.name)
    (dist / ".nojekyll").write_text("", encoding="utf-8")
    return dist / "index.html"


def main() -> int:
    parser = argparse.ArgumentParser(description="Gera o site Preço Histórico Games")
    parser.add_argument("--check", action="store_true", help="só valida data/*.json")
    parser.add_argument(
        "--com-apis",
        action="store_true",
        help="atualiza Steam/CheapShark (ITAD se ITAD_API_KEY existir) antes de gerar",
    )
    args = parser.parse_args()
    if args.check:
        ofertas = carregar_ofertas(RAIZ / "data" / "ofertas.json")
        cupons = carregar_cupons(RAIZ / "data" / "cupons.json")
        steam = ofertas_steam_cache(RAIZ)
        print(
            f"OK: {len(ofertas)} curadas + {len(steam)} Steam (cache), "
            f"{len(cupons)} cupons válidos"
        )
        return 0
    saida = gerar(com_apis=args.com_apis)
    print(f"Site gerado em {saida} (+ áreas por plataforma e cupons)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
