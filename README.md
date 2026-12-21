# Preço Histórico Games 🎮🏷️

Eu sou o Gabriel e criei este site como a vitrine do meu canal **Preço Histórico Games**: todo dia eu confiro promoções de jogos de Nintendo, PlayStation, Xbox e PC, e posto aqui só desconto de verdade — com preço antigo, preço novo, loja e a data em que conferi.

A ideia é simples: jogo bom não precisa custar caro, mas promoção boa some rápido. Então eu junto tudo num lugar só, com hero com as melhores ofertas, mini abas por plataforma, busca, ordenação por desconto e paginação, pra tu achar em segundos o que vale a pena hoje. Cada card tem a capa oficial do jogo e, passando o mouse, a box abre um pouco e toca uma prévia do trailer maior — tirou o mouse, o vídeo para e volta a capa. Cada plataforma tem sua área própria (Nintendo, PlayStation, Xbox, PC, Físicos e hardware e Cupons).

## Como funciona

- As ofertas, os cupons e os itens físicos vivem em `data/ofertas.json`, `data/cupons.json` e `data/fisicos.json`. Eu atualizo esses arquivos com o que conferi nas lojas — preço que eu não confirmei não entra.
- Um gerador em Python (Jinja2) transforma os dados num site estático em `dist/`. Sem banco, sem servidor: rápido e de graça pra hospedar.
- A validação em `src/modelos.py` não deixa passar oferta sem data de conferência, plataforma errada ou desconto que não bate com os preços. Se eu errar na digitação, o build quebra antes de publicar besteira.
- No navegador, o JavaScript cuida das abas da home (Destaques, Nintendo, PlayStation, Xbox, PC, Cupons), da busca, da ordenação (maior desconto ou menor preço), do botão de copiar cupom e da prévia em vídeo: passar o mouse expande o card e toca o trailer, tirar o mouse para o vídeo e volta a capa; o trailer só carrega no hover, foco ou toque — nada de vídeo pesando no carregamento da página.
- Capa e trailer são material oficial dos jogos, buscados na API pública da Steam por `src/midia.py` e guardados em `data/cache/midia.json`. O gerador lê só esse cache, então o build continua offline. Jogo sem mídia confiável (console, coletânea que não existe na Steam) ganha arte CSS com as iniciais — prefiro isso a capa errada ou hotlink frágil.

## Rodando local

```bash
python -m venv .venv
source .venv/bin/activate   # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m src.fontes --atualizar-steam  # coleta promoções Steam BR p/ data/cache/steam.json
python -m src.midia         # atualiza capa/trailer no cache (opcional, usa rede)
python -m src.gerador       # gera dist/ (home + áreas + físicos/hardware + cupons)
python -m http.server -d dist 8000
```

Aí é só abrir http://localhost:8000. Pra só validar os dados sem gerar o site: `python -m src.gerador --check`. Testes: `python -m pytest -q`.

## Publicando

O deploy é automático no GitHub Pages pelo workflow em `.github/workflows/pages.yml`: a cada push na `main`, na mão (workflow_dispatch) e **de hora em hora** ele roda os testes, varre os preços da Steam em reais (`--com-apis`, com fallback pro cache se a rede falhar), gera o site e publica direto, sem commit automático. Promoção que acabou sai sozinha: oferta e cupom com `validade` passada somem na geração, e as novas da Steam entram na varredura seguinte. Console é curadoria minha em `data/ofertas.json` — entra quando eu registro e expira pela validade que eu cadastro.

## Estrutura

```
src/         gerador do site + modelos/validação das ofertas
data/        ofertas.json, cupons.json, fisicos.json e cache/ (mídia oficial)
templates/   template Jinja2 (home, áreas, físicos e cupons)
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
2. **Steam oficial (automática, PC em reais).** A loja da Steam tem endpoints públicos (`featuredcategories` e a busca de especiais, com `cc=br&l=portuguese`). A vitrine só devolve 10 especiais, então eu junto a busca de especiais (50 jogos) e confirmo o preço de cada um em `appdetails` — só entra o que a própria Steam cotar em **R$** com desconto, com capa oficial e link comum da loja (Steam não me paga afiliado; o card marca "via Steam API" e a data da coleta). O resultado fica em `data/cache/steam.json`, commitado: o build padrão lê o cache e continua offline, já com dezenas de ofertas. Pra atualizar na mão: `python -m src.fontes --atualizar-steam`. Curadoria repetida (mesmo título+loja) vence a automática; o mesmo jogo em outra loja continua aparecendo pra comparar.
3. **CheapShark: fora.** A API cota em dólar e este site é só em reais — fonte removida do build e do workflow, e a validação rejeita qualquer oferta que não seja BRL.
4. **IsThereAnyDeal (opcional, só PC).** A estrutura tá pronta em `src/fontes.py`, mas desligada: ela só liga se existir a variável de ambiente `ITAD_API_KEY`, e só entra oferta cotada em reais (chave gratuita no cadastro de app em [docs.isthereanydeal.com](https://docs.isthereanydeal.com); no GitHub Actions, ela entra como secret, nunca no código).
5. **Amazon PA-API: ainda não.** A API de produtos da Amazon exige conta de afiliado com vendas qualificadas recentes pra liberar acesso. Enquanto isso, a área **Físicos e hardware** (`data/fisicos.json`) junta jogo em mídia física, console e acessório com meu link de afiliado: preço só aparece quando eu conferi (com data); sem link direto do produto, o botão abre a busca na Amazon com minha tag, rotulado como busca, e o preço é o que tiver lá. O código nunca inventa ASIN nem preço.

Resumo: curadoria manda no console e nos destaques, a Steam enche a área de PC em reais, e o build nunca depende de rede pra funcionar — sem rede, ele usa o último cache.

Repositório: `preco-historico-games` — publicado em https://gabriel-sys-hub.github.io/preco-historico-games/
