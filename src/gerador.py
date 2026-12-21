"""Gerador estático do Preço Histórico Games.

Uso:  python -m src.gerador          (gera dist/index.html + assets, offline)
      python -m src.gerador --com-apis  (soma deals de PC das APIs)
      python -m src.gerador --check  (só valida os dados, sem gerar)
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src.fontes import mesclar, ofertas_cheapshark, ofertas_itad  # noqa: E402
from src.modelos import PLATAFORMAS, carregar_cupons, carregar_ofertas  # noqa: E402

LINKS = {
    "youtube": "https://www.youtube.com/@PrecoHistoricoGames",
    "whatsapp": "https://whatsapp.com/channel/0029Vb9aXzLJpe8pWdWawx3W",
    "instagram": "https://www.instagram.com/precohistoricogames/",
}


def gerar(raiz: Path = RAIZ, hoje: date | None = None, com_apis: bool = False) -> Path:
    ofertas = carregar_ofertas(raiz / "data" / "ofertas.json")
    if com_apis:
        # Fontes automáticas de PC são opcionais e nunca derrubam o build:
        # sem rede, o CheapShark cai pro cache e o ITAD fica desligado.
        automaticas = ofertas_cheapshark(raiz, hoje) + ofertas_itad(hoje)
        ofertas = mesclar(ofertas, automaticas)
    cupons = carregar_cupons(raiz / "data" / "cupons.json")
    # Maior desconto primeiro; sem desconto conhecido vai pro fim.
    ofertas.sort(key=lambda o: (-(o.desconto_pct or 0), o.preco_novo))
    env = Environment(
        loader=FileSystemLoader(raiz / "templates"),
        autoescape=select_autoescape(["html"]),
    )
    html = env.get_template("index.html.j2").render(
        ofertas=ofertas,
        cupons=cupons,
        plataformas=PLATAFORMAS,
        links=LINKS,
        gerado_em=(hoje or date.today()).strftime("%d/%m/%Y"),
        total_ofertas=len(ofertas),
    )
    dist = raiz / "dist"
    dist.mkdir(exist_ok=True)
    (dist / "index.html").write_text(html, encoding="utf-8")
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
        help="inclui deals automáticos de PC (CheapShark; ITAD se ITAD_API_KEY existir)",
    )
    args = parser.parse_args()
    if args.check:
        ofertas = carregar_ofertas(RAIZ / "data" / "ofertas.json")
        cupons = carregar_cupons(RAIZ / "data" / "cupons.json")
        print(f"OK: {len(ofertas)} ofertas, {len(cupons)} cupons válidos")
        return 0
    saida = gerar(com_apis=args.com_apis)
    print(f"Site gerado em {saida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
