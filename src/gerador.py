"""Gerador estático do Preço Histórico Games.

Uso:  python -m src.gerador          (offline: curadoria + cache Steam)
      python -m src.gerador --com-apis  (varredura Steam BRL + ITAD BRL)
      python -m src.gerador --check  (só valida os dados, sem gerar)

Páginas: index.html (home com abas), nintendo.html, playstation.html,
xbox.html, pc.html, fisicos.html e cupons.html. Capa/trailer vêm do cache commitado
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

from src.fontes import (  # noqa: E402
    fisicos_auto,
    fisicos_auto_cache,
    mesclar,
    mesclar_fisicos,
    ofertas_epic,
    ofertas_eshop,
    ofertas_eshop_cache,
    ofertas_epic_cache,
    ofertas_gog,
    ofertas_gog_cache,
    ofertas_itad,
    ofertas_playstation,
    ofertas_playstation_cache,
    ofertas_steam,
    ofertas_steam_cache,
    ofertas_xbox,
    ofertas_xbox_cache,
)
from src.midia import carregar_cache  # noqa: E402
from src.modelos import (
    CATEGORIAS_PERIFERICOS,
    PLATAFORMAS,
    Oferta,
    carregar_cupons,
    carregar_fisicos,
    carregar_ofertas,
)  # noqa: E402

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
    ("fisicos", "Físicos e hardware", None),
    ("perifericos", "Periféricos", None),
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
    hoje = hoje or date.today()
    ofertas = carregar_ofertas(raiz / "data" / "ofertas.json")
    if com_apis:
        # Varredura horária: Steam fresca em reais (sem rede = cache).
        # Nada em dólar: CheapShark saiu; ITAD só entra se cotar BRL.
        automaticas = (
            ofertas_steam(raiz) + ofertas_gog(raiz) + ofertas_eshop(raiz)
            + ofertas_epic(raiz) + ofertas_playstation(raiz)
            + ofertas_xbox(raiz) + ofertas_itad(hoje)
        )
    else:
        automaticas = (
            ofertas_steam_cache(raiz) + ofertas_gog_cache(raiz)
            + ofertas_eshop_cache(raiz) + ofertas_epic_cache(raiz)
            + ofertas_playstation_cache(raiz) + ofertas_xbox_cache(raiz)
        )
    ofertas = mesclar(ofertas, automaticas)
    # Promoção vencida sai do site: validade passada não aparece.
    ofertas = [o for o in ofertas if o.validade is None or o.validade >= hoje]
    ofertas = aplicar_midia(ofertas, raiz)
    cupons = [
        c
        for c in carregar_cupons(raiz / "data" / "cupons.json")
        if c.validade is None or c.validade >= hoje
    ]
    # Físicos/hardware/periféricos: promoção real automática da KaBuM
    # (cache no build offline); card de busca curado só como fallback.
    automaticos = fisicos_auto(raiz) if com_apis else fisicos_auto_cache(raiz)
    curados = [
        i
        for i in carregar_fisicos(raiz / "data" / "fisicos.json")
        + carregar_fisicos(raiz / "data" / "perifericos.json")
        if i.validade is None or i.validade >= hoje
    ]
    itens_fisicos = mesclar_fisicos(curados, automaticos)
    fisicos = [i for i in itens_fisicos
               if i.categoria not in CATEGORIAS_PERIFERICOS]
    perifericos = [i for i in itens_fisicos
                   if i.categoria in CATEGORIAS_PERIFERICOS]
    # Maior desconto primeiro; sem desconto conhecido vai pro fim.
    ofertas.sort(key=lambda o: (-(o.desconto_pct or 0), o.preco_novo))
    env = Environment(
        loader=FileSystemLoader(raiz / "templates"),
        autoescape=select_autoescape(["html"]),
    )
    template = env.get_template("index.html.j2")
    dist = raiz / "dist"
    dist.mkdir(exist_ok=True)
    destaques = sorted(
        (o for o in ofertas if o.imagem),
        key=lambda o: (not o.historico, -(o.desconto_pct or 0), o.preco_novo),
    )[:4]
    from collections import Counter

    contagem_generos = Counter(g for o in ofertas for g in o.generos)
    ordem_generos = [
        "RPG", "Ação", "Aventura", "Corrida", "Esporte", "Terror",
        "Estratégia", "Simulação", "Plataforma", "Indie", "Casual",
        "Quebra-cabeça", "Luta", "Tiro", "Arcade",
    ]
    generos = [
        (g, contagem_generos[g]) for g in ordem_generos if contagem_generos[g]
    ]
    lojas = sorted({o.loja for o in ofertas})
    acabando = sorted(
        (o for o in ofertas if o.validade and hoje <= o.validade),
        key=lambda o: (o.validade, -(o.desconto_pct or 0)),
    )[:12]
    tiles = (
        [(rotulo, slug + ".html", sum(1 for o in ofertas if o.plataforma == plat))
         for slug, rotulo, plat in AREAS if plat]
        + [(g, f"index.html?genero={g}", n) for g, n in generos[:6]]
        + [("Físicos", "fisicos.html", len(fisicos)),
           ("Periféricos", "perifericos.html", len(perifericos)),
           ("Cupons", "cupons.html", len(cupons))]
    )
    comum = {
        "destaques": destaques,
        "generos": generos,
        "lojas": lojas,
        "acabando": acabando,
        "tiles": tiles,
        "cupons": cupons,
        "fisicos": fisicos,
        "perifericos": perifericos,
        "plataformas": PLATAFORMAS,
        "areas": AREAS,
        "links": LINKS,
        "gerado_em": hoje.strftime("%d/%m/%Y"),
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
        help="varredura Steam+GOG+eShop+Epic+PS Store+Xbox+físicos KaBuM em reais (ITAD BRL se ITAD_API_KEY existir)",
    )
    args = parser.parse_args()
    if args.check:
        ofertas = carregar_ofertas(RAIZ / "data" / "ofertas.json")
        cupons = carregar_cupons(RAIZ / "data" / "cupons.json")
        fisicos = carregar_fisicos(RAIZ / "data" / "fisicos.json")
        steam = ofertas_steam_cache(RAIZ)
        gog = ofertas_gog_cache(RAIZ)
        epic = ofertas_epic_cache(RAIZ)
        eshop = ofertas_eshop_cache(RAIZ)
        playstation = ofertas_playstation_cache(RAIZ)
        xbox = ofertas_xbox_cache(RAIZ)
        perifericos = carregar_fisicos(RAIZ / "data" / "perifericos.json")
        automaticos = fisicos_auto_cache(RAIZ)
        print(
            f"OK: {len(ofertas)} curadas + {len(steam)} Steam + {len(gog)} GOG "
            f"+ {len(eshop)} eShop + {len(epic)} Epic "
            f"+ {len(playstation)} PS Store + {len(xbox)} Xbox (cache), "
            f"{len(cupons)} cupons, "
            f"{len(automaticos)} físicos/hardware/periféricos automáticos KaBuM (cache), "
            f"{len(fisicos)} físicos/hardware e {len(perifericos)} periféricos curados (fallback)"
        )
        return 0
    saida = gerar(com_apis=args.com_apis)
    print(f"Site gerado em {saida} (+ áreas por plataforma e cupons)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
