# Preço Histórico Games 🎮🏷️

Eu sou o Gabriel e criei este site como a vitrine do meu canal **Preço Histórico Games**: todo dia eu confiro promoções de jogos de Nintendo, PlayStation, Xbox e PC, e posto aqui só desconto de verdade — com preço antigo, preço novo, loja e a data em que conferi.

A ideia é simples: jogo bom não precisa custar caro, mas promoção boa some rápido. Então eu junto tudo num lugar só, com hero com as melhores ofertas, tiles de categoria, mini abas por plataforma, busca em destaque, filtros combináveis por gênero, faixa de preço, desconto mínimo e loja, ordenação por relevância/desconto/preço/validade e paginação, pra tu achar em segundos o que vale a pena hoje. Cada card tem a capa oficial do jogo e, passando o mouse, a box abre um pouco e toca uma prévia do trailer maior — tirou o mouse, o vídeo para e volta a capa. Cada plataforma tem sua área própria (Nintendo, PlayStation, Xbox, PC, Físicos e hardware, Periféricos e Cupons).

## Como funciona

- As ofertas, os cupons e os itens físicos vivem em `data/ofertas.json`, `data/cupons.json`, `data/fisicos.json` e `data/perifericos.json`. Eu atualizo esses arquivos com o que conferi nas lojas — preço que eu não confirmei não entra.
- Um gerador em Python (Jinja2) transforma os dados num site estático em `dist/`. Sem banco, sem servidor: rápido e de graça pra hospedar.
- A validação em `src/modelos.py` não deixa passar oferta sem data de conferência, plataforma errada ou desconto que não bate com os preços. Se eu errar na digitação, o build quebra antes de publicar besteira.
- No navegador, o JavaScript cuida das abas da home (Destaques, Nintendo, PlayStation, Xbox, PC, Cupons), da busca, da ordenação (maior desconto ou menor preço), do botão de copiar cupom e da prévia em vídeo: passar o mouse expande o card e toca o trailer, tirar o mouse para o vídeo e volta a capa; o trailer só carrega no hover, foco ou toque — nada de vídeo pesando no carregamento da página.
- Capa e trailer são material oficial dos jogos, buscados na API pública da Steam por `src/midia.py` e guardados em `data/cache/midia.json`. O gerador lê só esse cache, então o build continua offline. Jogo sem mídia confiável (console, coletânea que não existe na Steam) ganha arte CSS com as iniciais — prefiro isso a capa errada ou hotlink frágil.

## Rodando local

```bash
python -m venv .venv
source .venv/bin/activate   # no Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m src.fontes --atualizar-tudo   # Steam + GOG + Epic + eShop + PS Store + Xbox + físicos KaBuM em reais p/ data/cache/
python -m src.midia         # atualiza capa/trailer no cache (opcional, usa rede)
python -m src.gerador       # gera dist/ (home + áreas + físicos/hardware + cupons)
python -m http.server -d dist 8000
```

Aí é só abrir http://localhost:8000. Pra só validar os dados sem gerar o site: `python -m src.gerador --check`. Testes: `python -m pytest -q`.

## Publicando

O deploy é automático no GitHub Pages pelo workflow em `.github/workflows/pages.yml`: a cada push na `main`, na mão (workflow_dispatch) e **de hora em hora** ele roda os testes, varre os preços da Steam, da GOG, da eShop Brasil, da Epic, da PS Store, da Xbox Store e dos físicos/hardware/periféricos da KaBuM em reais (`--com-apis`, com fallback pro cache se a rede falhar), gera o site e publica direto, sem commit automático. Promoção que acabou sai sozinha: oferta e cupom com `validade` passada somem na geração, e as novas da Steam entram na varredura seguinte. Nintendo entra automático da eShop, PlayStation da grade de ofertas da PS Store e Xbox da lista de ofertas da Microsoft Store confirmada no Display Catalog (abaixo); os destaques são curadoria minha em `data/ofertas.json` e expiram pela validade que eu cadastro.

## Estrutura

```
src/         gerador do site + modelos/validação das ofertas
data/        ofertas.json, cupons.json, fisicos.json, perifericos.json e cache/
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

1. **Curadoria manual.** As melhores ofertas eu confiro na loja e registro em `data/ofertas.json`, com preço, data da conferência e link — curadoria repetida (título+loja) vence a automática.
1a. **PlayStation Store (automática, em reais).** Não há API pública oficial documentada, mas o site da loja usa um GraphQL público (`web.np.playstation.com/api/graphql/v1/op`, operação `categoryGridRetrieve` com hash persistido, sem login): eu pagino a categoria de ofertas das Américas (`35027334-375e-423b-b500-0d4d85eff784`) com locale pt-BR e filtro de jogo completo — só entra preço em **R$** com desconto real, e preço exclusivo de assinatura (PS Plus) fica fora. Limites honestos: a grade não informa a validade (a oferta sai na varredura horária quando acaba) nem o gênero por item (marco pelas páginas filtradas por gênero da própria grade), e se a Sony rotacionar o hash da operação a coleta cai pro último cache até eu atualizar o hash. Cache em `data/cache/playstation.json`.
1b. **Xbox/Microsoft Store (automática, em reais).** A lista pública de ofertas pt-br (`microsoft.com/pt-br/store/deals/games/xbox`, paginada por `skipitems`) entra só como catálogo (título, productId, capa, link); confirmo cada preço no Display Catalog público da Microsoft (`displaycatalog.mp.microsoft.com/v7.0/products?market=BR&languages=pt-br`, lotes de bigIds): só entra jogo com compra cotada em **BRL** e desconto real, pré-venda e add-on ficam fora, e a validade vem do fim da oferta informado pela fonte. Cache em `data/cache/xbox.json`.
2. **eShop Brasil (automática, Nintendo em reais).** A loja da Nintendo BR usa busca Algolia pública no navegador (índice `store_all_products_pt_br`, chave de busca pública embutida no site) com faceta de promoções — são milhares de itens em oferta. Eu uso essa lista só como catálogo (título, nsuid, capa, gênero), em segmentos de plataforma × faixa de preço pra furar o teto de 1.000 hits da busca, e confirmo cada preço na API de preços da própria Nintendo (`api.ec.nintendo.com/v1/price?country=BR&lang=pt`, lotes de 50): só entra jogo base digital `onsale` com desconto cotado em BRL e validade futura, com link da eShop BR. O índice antigo `ncom_game_pt_br` está congelado em 2022, então preço dele eu não uso. Cache em `data/cache/eshop.json`.
3. **Steam oficial (automática, PC em reais).** Pagino a busca de especiais da loja (`cc=br&l=portuguese`, 50 por página) até centenas de jogos e confirmo o preço em `appdetails` em lote — só entra o que a própria Steam cotar em **R$** com desconto, com capa oficial e link comum da loja (Steam não me paga afiliado; o card marca a fonte e a data da coleta). Cache commitado em `data/cache/steam.json`: o build padrão lê o cache e continua offline.
4. **GOG (automática, PC em reais).** O catálogo público da loja (`catalog.gog.com`) cota em dólar se eu não pedir `currencyCode=BRL` — peço, confiro a moeda item a item e só entra BRL com desconto, paginado. Cache em `data/cache/gog.json`.
5. **Epic Games Store (automática, rende pouco).** O GraphQL público não responde anônimo; o endpoint público de promoções quase só traz jogo grátis. Fica defensivo: só entra oferta paga com desconto cotada em BRL. Cache em `data/cache/epic.json`.
6. **CheapShark: fora.** A API cota em dólar e este site é só em reais — fonte removida do build e do workflow, e a validação rejeita qualquer oferta que não seja BRL.
7. **IsThereAnyDeal (opcional, só PC).** A estrutura tá pronta em `src/fontes.py`, mas desligada: ela só liga se existir a variável de ambiente `ITAD_API_KEY`, e só entra oferta cotada em reais (chave gratuita no cadastro de app em [docs.isthereanydeal.com](https://docs.isthereanydeal.com); no GitHub Actions, ela entra como secret, nunca no código).
8. **Físicos, hardware e periféricos (automático, KaBuM em reais).** Card de "buscar na Amazon" ninguém clica, então essas áreas vêm do catálogo público que o próprio site da KaBuM usa (`servicespub.prod.api.aws.grupokabum.com.br/catalog/v2/products-by-category/<categoria>`, sem login): varro gamer, periféricos, computadores (monitor), cadeiras e hardware (SSD) de hora em hora, classifico pelo menu que a fonte informa (console, controle, jogo físico, acessório, SSD, mouse, teclado, headset, monitor, cadeira, mousepad, webcam/microfone) e só entra produto disponível, sem pré-venda, com foto, link direto e desconto de pelo menos 5% — o preço em destaque é o do Pix, o valor cheio/cartão vai riscado e explicado no card. Cache em `data/cache/fisicos-auto.json`; sem rede, o build usa o último cache. Testei as outras lojas e elas barram leitura automática sem login (não contorno bloqueio): TerabyteShop (Cloudflare 403), Pichau (403), Magazine Luiza e Casas Bahia (Akamai 403), Shopee (403 pedindo login) e Americanas (produtos só no cliente, sem API pública utilizável). **Amazon PA-API: ainda não** — ela exige conta de afiliado com vendas qualificadas recentes pra liberar acesso; meus cards curados de busca na Amazon (`data/fisicos.json`, `data/perifericos.json`) só voltam como fallback se a coleta automática zerar, e o código nunca inventa ASIN nem preço.

Resumo: curadoria manda nos destaques, eShop enche a área Nintendo, PS Store a de PlayStation, Xbox Store a de Xbox e Steam/GOG a de PC em reais (centenas de ofertas em cada uma), gênero vem da fonte de cada jogo (sem gênero informado, o card só fica fora do filtro de gênero), e o build nunca depende de rede pra funcionar — sem rede, ele usa o último cache.

Repositório: `preco-historico-games` — publicado em https://gabriel-sys-hub.github.io/preco-historico-games/
