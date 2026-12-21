"""Capa e trailer oficiais dos jogos, via API pública da Steam.

Eu uso a Steam só como fonte de mídia (capa + trailer oficial do jogo),
mesmo para oferta de console — a arte é do jogo, não da loja. O fluxo:

1. `python -m src.midia` busca cada título de data/ofertas.json na
   busca da loja Steam e pega capa (header) e trailer mp4 oficiais.
2. O resultado fica em data/cache/midia.json, commitado no repo.
3. O gerador lê só o cache — build offline e CI nunca dependem de rede.

Título que não casa com confiança (ex.: console, coletânea que não
existe na Steam) fica sem mídia e o card usa arte CSS com as iniciais.
Nunca invento imagem nem uso hotlink de site aleatório.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from datetime import date
from difflib import SequenceMatcher
from pathlib import Path
from typing import Callable

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from src.modelos import carregar_ofertas  # noqa: E402

BUSCA_URL = "https://store.steampowered.com/api/storesearch/?term={termo}&l=portuguese&cc=BR"
DETALHES_URL = "https://store.steampowered.com/api/appdetails?appids={appid}&cc=BR&l=portuguese"
USER_AGENT = "PrecoHistoricoGames/1.0 (site de ofertas; contato via GitHub)"
SIMILARIDADE_MINIMA = 0.72

BuscarJson = Callable[[str], object]


def buscar_json(url: str, timeout: int = 15) -> object:
    pedido = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
        return json.loads(resposta.read().decode("utf-8"))


def normalizar(titulo: str) -> str:
    """Tira sufixo de plataforma/edição e acento pra comparar títulos."""
    texto = re.sub(r"\((?:PS4|PS5|PS4/PS5|Switch 2|Switch|Xbox[^)]*)\)", "", titulo)
    texto = re.sub(
        r"\b(Special|Deluxe|Definitive|Ultimate|Complete|GOTY)( Edition)?\b", "", texto
    )
    texto = unicodedata.normalize("NFKD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-z0-9 ]", " ", texto.lower())
    texto = re.sub(r"\s+", " ", texto).strip()
    # Título em pt-BR na eShop, em inglês na Steam
    return texto.replace("a saga skywalker", "the skywalker saga")


def similaridade(a: str, b: str) -> float:
    na, nb = normalizar(a), normalizar(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    # Um contido no outro (ex.: "Devil May Cry 5" x "Devil May Cry 5 Special Edition")
    if na in nb or nb in na:
        return 0.9
    return SequenceMatcher(None, na, nb).ratio()


def escolher_resultado(titulo: str, itens: object) -> dict | None:
    """Melhor item da busca Steam, só se casar com confiança."""
    if not isinstance(itens, list):
        return None
    melhor, nota = None, 0.0
    for item in itens:
        if not isinstance(item, dict) or not item.get("id") or not item.get("name"):
            continue
        atual = similaridade(titulo, str(item["name"]))
        nome = normalizar(str(item["name"]))
        # DLC/passe não é o jogo base
        if any(x in nome for x in ("season pass", " dlc", "soundtrack", " pack", "demo")) and not any(
            x in normalizar(titulo) for x in ("season pass", "dlc", "soundtrack")
        ):
            atual -= 0.35
        # Expansão com nome maior que o jogo base (ex.: "Valhalla - The Siege
        # of Paris") não representa a oferta; sem o base, fica sem mídia.
        base = normalizar(titulo)
        if nome.startswith(base + " ") and atual < 1.0:
            atual -= 0.25
        if atual > nota:
            melhor, nota = item, atual
    return melhor if nota >= SIMILARIDADE_MINIMA else None


def extrair_midia(detalhes: object, appid: int) -> dict:
    """Capa e trailer mp4 oficiais da resposta de appdetails."""
    vazio = {"imagem": None, "video": None}
    if not isinstance(detalhes, dict):
        return vazio
    entrada = detalhes.get(str(appid)) or {}
    dados = entrada.get("data") if entrada.get("success") else None
    if not isinstance(dados, dict):
        return vazio
    imagem = dados.get("header_image") or dados.get("capsule_imagev5")
    video = None
    filmes = dados.get("movies") or []
    for filme in filmes:
        filme = filme or {}
        mp4 = filme.get("mp4") or {}
        video = mp4.get("480") or mp4.get("max")
        if not video and filme.get("id"):
            # A Steam trocou mp4 por HLS/DASH no appdetails, mas o CDN
            # oficial ainda serve o trailer 480p pelo id do filme.
            # Confirmo com HEAD antes de guardar (ver _video_existe).
            video = (
                "https://cdn.akamai.steamstatic.com/steam/apps/"
                f"{filme['id']}/movie480.mp4"
            )
        if video:
            break
    return {
        "imagem": imagem if isinstance(imagem, str) and imagem.startswith("http") else None,
        "video": video if isinstance(video, str) and video.startswith("http") else None,
    }


def _video_existe(url: str) -> bool:
    try:
        pedido = urllib.request.Request(
            url, method="HEAD", headers={"User-Agent": USER_AGENT}
        )
        with urllib.request.urlopen(pedido, timeout=10) as resposta:
            return resposta.status == 200
    except Exception:
        return False


def buscar_midia(titulo: str, buscar: BuscarJson = buscar_json) -> dict:
    """Busca capa+trailer de um título; falha de rede vira mídia vazia."""
    vazio = {"imagem": None, "video": None, "steam_appid": None, "steam_nome": None}
    try:
        termo = urllib.parse.quote(normalizar(titulo) or titulo)
        resposta = buscar(BUSCA_URL.format(termo=termo))
        itens = resposta.get("items") if isinstance(resposta, dict) else None
        escolhido = escolher_resultado(titulo, itens)
        if not escolhido:
            return vazio
        appid = int(escolhido["id"])
        detalhes = buscar(DETALHES_URL.format(appid=appid))
        midia = extrair_midia(detalhes, appid)
        if midia["video"] and not _video_existe(midia["video"]):
            midia["video"] = None
        return {**midia, "steam_appid": appid, "steam_nome": escolhido["name"]}
    except Exception:
        return vazio


def caminho_cache(raiz: Path) -> Path:
    return raiz / "data" / "cache" / "midia.json"


def carregar_cache(raiz: Path) -> dict:
    caminho = caminho_cache(raiz)
    if not caminho.exists():
        return {}
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
        return dados if isinstance(dados, dict) else {}
    except (OSError, ValueError):
        return {}


def atualizar_cache(
    raiz: Path = RAIZ,
    buscar: BuscarJson = buscar_json,
    hoje: date | None = None,
    forcar: bool = False,
) -> dict:
    """Preenche o cache para os títulos atuais das ofertas."""
    ofertas = carregar_ofertas(raiz / "data" / "ofertas.json")
    cache = carregar_cache(raiz)
    for oferta in ofertas:
        atual = cache.get(oferta.titulo)
        if atual and atual.get("imagem") and not forcar:
            continue
        midia = buscar_midia(oferta.titulo, buscar)
        cache[oferta.titulo] = {
            **midia,
            "buscado_em": (hoje or date.today()).isoformat(),
        }
    caminho = caminho_cache(raiz)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return cache


def main() -> int:
    forcar = "--forcar" in sys.argv
    cache = atualizar_cache(forcar=forcar)
    ofertas = carregar_ofertas(RAIZ / "data" / "ofertas.json")
    com_imagem = com_video = 0
    for oferta in ofertas:
        midia = cache.get(oferta.titulo) or {}
        com_imagem += bool(midia.get("imagem"))
        com_video += bool(midia.get("video"))
        estado = "imagem+vídeo" if midia.get("video") else (
            "só imagem" if midia.get("imagem") else "SEM MÍDIA"
        )
        print(f"{estado:12} {oferta.titulo} -> {midia.get('steam_nome')}")
    print(f"\n{com_imagem}/{len(ofertas)} com imagem, {com_video}/{len(ofertas)} com vídeo")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
