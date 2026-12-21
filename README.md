# Preço Histórico Games 🎮🏷️

Eu sou o Gabriel e criei este site como a vitrine do meu canal **Preço Histórico Games**: todo dia eu confiro promoções de jogos de Nintendo, PlayStation, Xbox e PC, e posto aqui só desconto de verdade — com preço antigo, preço novo, loja e a data em que conferi.

A ideia é simples: jogo bom não precisa custar caro, mas promoção boa some rápido. Então eu junto tudo num lugar só, com filtro por plataforma, busca e ordenação por desconto, pra tu achar em segundos o que vale a pena hoje.

## Como funciona

- As ofertas e os cupons vivem em `data/ofertas.json` e `data/cupons.json`. Eu atualizo esses arquivos com o que conferi nas lojas — preço que eu não confirmei não entra.
- Um gerador em Python (Jinja2) transforma os dados num site estático em `dist/`. Sem banco, sem servidor: rápido e de graça pra hospedar.
- A validação em `src/modelos.py` não deixa passar oferta sem data de conferência, plataforma errada ou desconto que não bate com os preços. Se eu errar na digitação, o build quebra antes de publicar besteira.
- No navegador, o JavaScript cuida do filtro por plataforma, da busca e da ordenação (maior desconto ou menor preço), além do botão de copiar cupom.

## Rodando local

```bash
python -m venv .venv
source .venv/bin/activate   # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m src.gerador       # gera dist/index.html
python -m http.server -d dist 8000
```

Aí é só abrir http://localhost:8000. Pra só validar os dados sem gerar o site: `python -m src.gerador --check`. Testes: `python -m pytest -q`.

## Publicando

O deploy é automático no GitHub Pages pelo workflow em `.github/workflows/pages.yml`: a cada push na `main`, ele roda os testes, gera o site e publica. Pra atualizar as ofertas, eu edito os JSON em `data/` e faço push.

## Estrutura

```
src/         gerador do site + modelos/validação das ofertas
data/        ofertas.json e cupons.json (o que eu conferi nas lojas)
templates/   template Jinja2 da página
static/      CSS e JavaScript originais
tests/       testes com pytest
dist/        site gerado (não vai pro Git)
```

## Transparência

Alguns links são de afiliado (#publi): se tu comprar por eles, eu ganho uma comissão sem custo extra pra ti, e isso ajuda a manter o canal. Como associado da Amazon, eu ganho com compras qualificadas. Preço muda sem aviso — confere o valor final na loja antes de fechar.

Me acha também no [YouTube](https://www.youtube.com/@PrecoHistoricoGames), no [WhatsApp de ofertas](https://whatsapp.com/channel/0029Vb9aXzLJpe8pWdWawx3W) e no [Instagram](https://www.instagram.com/precohistoricogames/).

## De onde vêm as ofertas (fontes e limites)

Sendo bem direto sobre como esse tipo de site se alimenta:

1. **Curadoria manual — minha fonte principal.** As ofertas de console (Nintendo, PlayStation, Xbox) e as melhores de PC eu confiro na loja e registro em `data/ofertas.json`, com preço, data da conferência e link. Não existe API pública oficial da eShop ou da PS Store pra puxar promoção automaticamente; site de curadoria trabalha assim mesmo, na mão, e é isso que garante que o preço postado é o preço que eu vi.
2. **CheapShark (opcional, só PC).** A [API pública do CheapShark](https://www.cheapshark.com/api) não pede chave e lista deals de PC de várias lojas. Eu uso com `python -m src.gerador --com-apis`: o resultado fica em cache em `data/cache/` e, se a rede cair, o site gera do mesmo jeito com o que já tinha. Limite importante: os preços de lá são em **dólar**, então o card mostra US$ e avisa — eu não converto com câmbio chutado.
3. **IsThereAnyDeal (opcional, só PC).** A estrutura tá pronta em `src/fontes.py`, mas desligada: ela só liga se existir a variável de ambiente `ITAD_API_KEY` (chave gratuita no cadastro de app em [docs.isthereanydeal.com](https://docs.isthereanydeal.com); no GitHub Actions, ela entra como secret, nunca no código).
4. **Amazon PA-API: ainda não.** A API de produtos da Amazon exige conta de afiliado com vendas qualificadas recentes pra liberar acesso. Enquanto isso, meus links da Amazon são os que eu gero manualmente no painel de afiliado — o código só aplica minha tag numa URL real que eu já registrei, nunca inventa link de produto.

Resumo: curadoria manda, API de PC complementa quando eu quero, e o build nunca depende de rede pra funcionar.

Repositório: `preco-historico-games` — publicado em https://gabriel-sys-hub.github.io/preco-historico-games/
