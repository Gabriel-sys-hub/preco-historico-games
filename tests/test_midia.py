import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.midia import (  # noqa: E402
    buscar_midia,
    carregar_cache,
    escolher_resultado,
    extrair_midia,
    normalizar,
)


def test_normalizar_tira_plataforma_e_edicao():
    assert normalizar("Devil May Cry 5 Special Edition (PS5)") == "devil may cry 5"
    assert normalizar("Sonic X Shadow Generations Deluxe (PS4/PS5)") == (
        "sonic x shadow generations"
    )
    assert normalizar("LEGO Star Wars: A Saga Skywalker") == (
        "lego star wars the skywalker saga"
    )


def test_escolher_resultado_exige_confianca():
    itens = [
        {"id": 1, "name": "Hades"},
        {"id": 2, "name": "Hades Soundtrack"},
        {"id": 3, "name": "Outro Jogo Qualquer"},
    ]
    assert escolher_resultado("Hades", itens)["id"] == 1
    # Coletânea que não existe na Steam não casa com jogo diferente
    assert escolher_resultado("UNCHARTED: The Nathan Drake Collection (PS4)", itens) is None
    # Expansão não representa o jogo base
    dlc = [{"id": 9, "name": "Assassin's Creed Valhalla - The Siege of Paris"}]
    assert escolher_resultado("Assassin's Creed Valhalla", dlc) is None


def test_extrair_midia_capa_e_trailer():
    detalhes = {
        "1145360": {
            "success": True,
            "data": {
                "header_image": "https://cdn.example/capsule.jpg",
                "movies": [{"id": 256801252, "name": "Trailer"}],
            },
        }
    }
    midia = extrair_midia(detalhes, 1145360)
    assert midia["imagem"] == "https://cdn.example/capsule.jpg"
    assert midia["video"].endswith("/256801252/movie480.mp4")
    assert extrair_midia({}, 1) == {"imagem": None, "video": None}
    assert extrair_midia({"1": {"success": False}}, 1)["imagem"] is None


def test_buscar_midia_offline_vira_vazio():
    def falhar(url):
        raise OSError("sem rede")

    midia = buscar_midia("Hades", buscar=falhar)
    assert midia["imagem"] is None and midia["video"] is None


def test_cache_commitado_tem_midia_das_ofertas():
    raiz = Path(__file__).resolve().parent.parent
    cache = carregar_cache(raiz)
    assert cache, "data/cache/midia.json precisa estar commitado"
    com_imagem = [t for t, m in cache.items() if m.get("imagem")]
    com_video = [t for t, m in cache.items() if m.get("video")]
    assert len(com_imagem) >= 10
    assert len(com_video) >= 10
    for midia in cache.values():
        for campo in ("imagem", "video"):
            if midia.get(campo):
                assert midia[campo].startswith("https://")
