"""Modelos e validação das ofertas e cupons.

Os dados vivem em JSON (data/ofertas.json e data/cupons.json) para eu
atualizar as promoções sem mexer no código. Nada de preço inventado:
campo que eu não conferi fica None e some do card.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

PLATAFORMAS = ("Nintendo", "PlayStation", "Xbox", "PC")
AMAZON_TAG = "precohistoric-20"
NUUVEM_UTM = {"utm_source": "afiliadosbf26", "utm_content": "xpte5vj"}


class OfertaInvalida(ValueError):
    """Erro de validação com a oferta e o campo problemáticos."""


def _data(valor: str | None, campo: str, titulo: str) -> date | None:
    if valor is None:
        return None
    try:
        return date.fromisoformat(valor)
    except (TypeError, ValueError) as exc:
        raise OfertaInvalida(f"{titulo}: campo {campo} não é data ISO: {valor!r}") from exc


def aplicar_afiliado(link: str | None, loja: str) -> str | None:
    """Aplica minha tag/UTM só em URL real que já veio no dado.

    Amazon: adiciono ?tag=precohistoric-20 numa URL da Amazon que eu
    já tenho — nunca monto ASIN nem link de produto do zero.
    Nuuvem: garanto meus parâmetros de afiliado na URL.
    Qualquer outra loja (incl. Mercado Livre): link passa intacto.
    """
    if not link:
        return None
    partes = urlparse(link)
    if partes.scheme not in ("http", "https") or not partes.netloc:
        raise OfertaInvalida(f"link inválido: {link!r}")
    query = dict(parse_qsl(partes.query))
    host = partes.netloc.lower()
    if "amazon." in host:
        query["tag"] = AMAZON_TAG
    elif host.endswith("nuuvem.com"):
        query.update(NUUVEM_UTM)
    else:
        return link
    return urlunparse(partes._replace(query=urlencode(query)))


@dataclass(frozen=True)
class Oferta:
    titulo: str
    plataforma: str
    loja: str
    preco_novo: float
    conferido_em: date
    preco_antigo: float | None = None
    desconto_pct: int | None = None
    historico: bool = False
    validade: date | None = None
    link: str | None = None
    nota: str | None = None
    fonte: str | None = None
    moeda: str = "BRL"  # site só em reais: outra moeda é rejeitada
    imagem: str | None = None  # capa oficial (cache de mídia da Steam)
    imagem_reserva: str | None = None  # capa menor, se a grande falhar
    video: str | None = None  # trailer oficial p/ prévia no hover
    generos: tuple[str, ...] = ()  # da fonte/curadoria; vazio = não sei

    @classmethod
    def de_dict(cls, bruto: dict) -> "Oferta":
        titulo = str(bruto.get("titulo") or "").strip()
        if not titulo:
            raise OfertaInvalida("oferta sem título")
        plataforma = bruto.get("plataforma")
        if plataforma not in PLATAFORMAS:
            raise OfertaInvalida(f"{titulo}: plataforma inválida {plataforma!r}")
        loja = str(bruto.get("loja") or "").strip()
        if not loja:
            raise OfertaInvalida(f"{titulo}: loja vazia")
        preco = bruto.get("preco_novo")
        if not isinstance(preco, (int, float)) or isinstance(preco, bool) or preco <= 0:
            raise OfertaInvalida(f"{titulo}: preco_novo inválido {preco!r}")
        antigo = bruto.get("preco_antigo")
        if antigo is not None and (not isinstance(antigo, (int, float)) or antigo <= preco):
            raise OfertaInvalida(f"{titulo}: preco_antigo deve ser maior que o novo")
        desconto = bruto.get("desconto_pct")
        if desconto is not None and not (0 < desconto < 100):
            raise OfertaInvalida(f"{titulo}: desconto_pct fora de 1–99")
        if antigo is not None and desconto is not None:
            calculado = round((1 - preco / antigo) * 100)
            if abs(calculado - desconto) > 1:
                raise OfertaInvalida(
                    f"{titulo}: desconto {desconto}% não bate com os preços ({calculado}%)"
                )
        conferido = _data(bruto.get("conferido_em"), "conferido_em", titulo)
        if conferido is None:
            raise OfertaInvalida(f"{titulo}: conferido_em é obrigatório (preço tem data)")
        return cls(
            titulo=titulo,
            plataforma=plataforma,
            loja=loja,
            preco_novo=float(preco),
            conferido_em=conferido,
            preco_antigo=float(antigo) if antigo is not None else None,
            desconto_pct=desconto,
            historico=bool(bruto.get("historico", False)),
            validade=_data(bruto.get("validade"), "validade", titulo),
            link=aplicar_afiliado(bruto.get("link"), loja),
            nota=bruto.get("nota"),
            fonte=bruto.get("fonte"),
            moeda=_moeda(bruto.get("moeda", "BRL"), titulo),
            imagem=_url_midia(bruto.get("imagem"), titulo),
            imagem_reserva=_url_midia(bruto.get("imagem_reserva"), titulo),
            video=_url_midia(bruto.get("video"), titulo),
            generos=_generos(bruto.get("generos"), titulo),
        )

    @property
    def iniciais(self) -> str:
        """Iniciais p/ arte CSS quando não há capa oficial."""
        palavras = [p for p in self.titulo.replace(":", " ").split() if p[0].isalnum()]
        return "".join(p[0].upper() for p in palavras[:2]) or "🎮"

    @property
    def preco_formatado(self) -> str:
        return formatar_preco(self.preco_novo, self.moeda)

    @property
    def preco_antigo_formatado(self) -> str | None:
        return formatar_preco(self.preco_antigo, self.moeda) if self.preco_antigo else None


@dataclass(frozen=True)
class Cupom:
    codigo: str
    loja: str
    descricao: str
    conferido_em: date
    validade: date | None = None
    link: str | None = None
    fonte: str | None = None

    @classmethod
    def de_dict(cls, bruto: dict) -> "Cupom":
        codigo = str(bruto.get("codigo") or "").strip()
        if not codigo:
            raise OfertaInvalida("cupom sem código")
        conferido = _data(bruto.get("conferido_em"), "conferido_em", codigo)
        if conferido is None:
            raise OfertaInvalida(f"{codigo}: conferido_em é obrigatório")
        return cls(
            codigo=codigo,
            loja=str(bruto.get("loja") or "").strip(),
            descricao=str(bruto.get("descricao") or "").strip(),
            conferido_em=conferido,
            validade=_data(bruto.get("validade"), "validade", codigo),
            link=aplicar_afiliado(bruto.get("link"), str(bruto.get("loja") or "")),
            fonte=bruto.get("fonte"),
        )


def _generos(valor: object, titulo: str) -> tuple[str, ...]:
    if valor is None:
        return ()
    if not isinstance(valor, (list, tuple)):
        raise OfertaInvalida(f"{titulo}: generos deve ser lista")
    limpos: list[str] = []
    for genero in valor:
        texto = str(genero or "").strip()
        if texto and texto not in limpos:
            limpos.append(texto)
    return tuple(limpos)


def _url_midia(valor: object, titulo: str) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not valor.startswith(("http://", "https://")):
        raise OfertaInvalida(f"{titulo}: URL de mídia inválida {valor!r}")
    return valor


MOEDAS = {"BRL": "R$"}


def _moeda(valor: str, titulo: str) -> str:
    moeda = str(valor or "BRL").upper()
    if moeda not in MOEDAS:
        raise OfertaInvalida(f"{titulo}: só aceito preço em reais (BRL), veio {valor!r}")
    return moeda


def formatar_preco(valor: float, moeda: str = "BRL") -> str:
    inteiro, _, centavos = f"{valor:,.2f}".partition(".")
    return f"{MOEDAS[moeda]} {inteiro.replace(',', '.')},{centavos}"


def formatar_reais(valor: float) -> str:
    return formatar_preco(valor, "BRL")


def carregar_ofertas(caminho: Path) -> list[Oferta]:
    brutos = json.loads(Path(caminho).read_text(encoding="utf-8"))
    ofertas = [Oferta.de_dict(b) for b in brutos]
    vistos: set[tuple[str, str, str]] = set()
    for oferta in ofertas:
        chave = (oferta.titulo.lower(), oferta.plataforma, oferta.loja.lower())
        if chave in vistos:
            raise OfertaInvalida(f"oferta duplicada: {oferta.titulo} ({oferta.plataforma})")
        vistos.add(chave)
    return ofertas


def carregar_cupons(caminho: Path) -> list[Cupom]:
    brutos = json.loads(Path(caminho).read_text(encoding="utf-8"))
    return [Cupom.de_dict(b) for b in brutos]


CATEGORIAS_FISICOS = (
    "Console", "Controle", "Jogo físico", "Acessório", "SSD",
    "Mouse", "Teclado", "Headset", "Monitor", "Cadeira",
    "Mousepad", "Webcam/Microfone",
)

# Áreas do site: físicos/hardware x periféricos (setup)
CATEGORIAS_PERIFERICOS = (
    "Mouse", "Teclado", "Headset", "Monitor", "Cadeira",
    "Mousepad", "Webcam/Microfone",
)


@dataclass(frozen=True)
class ItemFisico:
    """Mídia física/hardware/periférico com produto e preço reais.

    A fonte principal é automática (catálogo público da KaBuM, ver
    src/fontes.py): produto real, foto, preço em reais e link direto.
    Preço só entra com loja e data de conferência. Card de busca na
    Amazon (sem URL de produto registrada) só sobra como fallback
    quando a coleta automática não traz nada — rotulado como busca,
    sem preço inventado.
    """

    titulo: str
    categoria: str
    plataforma: str
    loja: str = "Amazon"
    preco_novo: float | None = None
    preco_antigo: float | None = None
    desconto_pct: int | None = None
    conferido_em: date | None = None
    validade: date | None = None
    link: str | None = None
    busca: str | None = None
    nota: str | None = None
    fonte: str | None = None
    imagem: str | None = None

    @classmethod
    def de_dict(cls, bruto: dict) -> "ItemFisico":
        titulo = str(bruto.get("titulo") or "").strip()
        if not titulo:
            raise OfertaInvalida("item físico sem título")
        categoria = bruto.get("categoria")
        if categoria not in CATEGORIAS_FISICOS:
            raise OfertaInvalida(f"{titulo}: categoria inválida {categoria!r}")
        plataforma = bruto.get("plataforma")
        if plataforma not in PLATAFORMAS:
            raise OfertaInvalida(f"{titulo}: plataforma inválida {plataforma!r}")
        preco = bruto.get("preco_novo")
        conferido = _data(bruto.get("conferido_em"), "conferido_em", titulo)
        if preco is not None:
            if not isinstance(preco, (int, float)) or isinstance(preco, bool) or preco <= 0:
                raise OfertaInvalida(f"{titulo}: preco_novo inválido {preco!r}")
            if conferido is None:
                raise OfertaInvalida(f"{titulo}: preço sem data de conferência")
        antigo = bruto.get("preco_antigo")
        if antigo is not None and (preco is None or antigo <= preco):
            raise OfertaInvalida(f"{titulo}: preco_antigo deve ser maior que o novo")
        desconto = bruto.get("desconto_pct")
        if desconto is not None:
            if not (0 < desconto < 100) or antigo is None or preco is None:
                raise OfertaInvalida(f"{titulo}: desconto sem preços que o sustentem")
            calculado = round((1 - preco / antigo) * 100)
            if abs(calculado - desconto) > 1:
                raise OfertaInvalida(
                    f"{titulo}: desconto {desconto}% não bate com os preços ({calculado}%)"
                )
        link = aplicar_afiliado(bruto.get("link"), "Amazon")
        busca = str(bruto.get("busca") or "").strip() or None
        if not link and not busca:
            raise OfertaInvalida(f"{titulo}: precisa de link de produto ou termo de busca")
        return cls(
            titulo=titulo,
            categoria=categoria,
            plataforma=plataforma,
            loja=str(bruto.get("loja") or "Amazon").strip(),
            preco_novo=float(preco) if preco is not None else None,
            preco_antigo=float(antigo) if antigo is not None else None,
            desconto_pct=desconto,
            conferido_em=conferido,
            validade=_data(bruto.get("validade"), "validade", titulo),
            link=link,
            busca=busca,
            nota=bruto.get("nota"),
            fonte=bruto.get("fonte"),
            imagem=_url_midia(bruto.get("imagem"), titulo),
        )

    @property
    def eh_busca(self) -> bool:
        return not self.link

    @property
    def link_final(self) -> str:
        if self.link:
            return self.link
        termo = urlencode({"k": self.busca, "tag": AMAZON_TAG})
        return f"https://www.amazon.com.br/s?{termo}"

    @property
    def iniciais(self) -> str:
        palavras = [p for p in self.titulo.replace(":", " ").split() if p[0].isalnum()]
        return "".join(p[0].upper() for p in palavras[:2]) or "📦"

    @property
    def icone(self) -> str:
        return {
            "Console": "🕹️",
            "Controle": "🎮",
            "Jogo físico": "💿",
            "Acessório": "🎧",
            "SSD": "💾",
            "Mouse": "🖱️",
            "Teclado": "⌨️",
            "Headset": "🎧",
            "Monitor": "🖥️",
            "Cadeira": "🪑",
            "Mousepad": "🟦",
            "Webcam/Microfone": "🎙️",
        }[self.categoria]

    @property
    def preco_formatado(self) -> str | None:
        return formatar_reais(self.preco_novo) if self.preco_novo else None

    @property
    def preco_antigo_formatado(self) -> str | None:
        return formatar_reais(self.preco_antigo) if self.preco_antigo else None


def carregar_fisicos(caminho: Path) -> list[ItemFisico]:
    caminho = Path(caminho)
    if not caminho.exists():
        return []
    brutos = json.loads(caminho.read_text(encoding="utf-8"))
    itens = [ItemFisico.de_dict(b) for b in brutos]
    vistos: set[str] = set()
    for item in itens:
        chave = item.titulo.lower()
        if chave in vistos:
            raise OfertaInvalida(f"item físico duplicado: {item.titulo}")
        vistos.add(chave)
    return itens
