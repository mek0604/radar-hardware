# Radar Hardware BR v2.0 ⚡

Ferramenta **100% gratuita, local e ultraleve** (~35 MB de RAM, zero dependências externas além do Python 3.12) feita sob medida para **garimpo, montagem e revenda de peças de PC e informática**.

## Como iniciar

Dê dois cliques em **`Iniciar_Radar.bat`** (ou rode `python app.py --open`).
O painel abrirá automaticamente em **http://127.0.0.1:8765**.

## Recursos principais

1. **🔍 Buscador Manual em Lojas Diretas ao Vivo (sem intermediários de comissão):**
   - **Lojas diretas de Hardware/Tech:** **KaBuM!** (preço PIX + OpenBox), **ChipArt** (preço PIX + OpenBox), **Guerra Digital** (preço PIX + estoque), **CiaPC**, **WAZ Hardware**, **Ibyte**, **Fujioka**, **Carrefour** e **Gatry Promoções**.
   - **🛒 Suas Lojas Favoritas em 1 Clique (+ botão "Abrir Tudo em Abas"):** Shopee, Amazon BR, Mercado Livre, AliExpress, KaBuM!, Pichau, Terabyte, Magazine Luiza, ChipArt e Keepa BR — todos pré-filtrados na sua busca e faixa de preço!
   - **Filtros inteligentes de hardware:** *"Só peça avulsa"* (oculta PC Gamer Completo, Notebooks e acessórios), *"Modelo exato"* (evita misturar `4060` com `4060 Ti` ou `5600` com `5600G/X`), filtro por loja e anti-lixo (*sucata, defeito, caixa vazia*).

2. **♻️ Seção Dedicada de Usados & Seminovos (1 Clique):**
   - Sempre visível no topo da busca (e em cada peça monitorada), pré-filtrada pelo seu termo e faixa de preço:
   - **Amazon Quase Novo** (Menor Preço e Relevância — itens *Usado Como Novo / Muito Bom* vendidos pela Amazon), **Mercado Livre Usados** (Menor Preço e **Publicados Hoje**), **OLX** (por UF e mais recentes), **Facebook Marketplace**, **KaBuM! OpenBox** e **ChipArt OpenBox**.

3. **🎟️ Radar de Cupons Relâmpago (Canais Públicos do Telegram):**
   - Monitora automaticamente a cada **45 segundos** os canais públicos de ofertas e cupons do Telegram (`@pcdofafapromo`, `@nerdofertas`, `@SamuelF3lipePromo`, `@promotop`, `@promoimporta`, `@CompraNoAli`, `@ofertaspcgamerbr` — e qualquer outro `@canal` que você adicionar!).
   - Extrai códigos copiáveis com **1 clique**, detecta loja (**Mercado Livre, Shopee, Amazon, AliExpress, KaBuM!, Pichau, Terabyte, Magalu**), marca automaticamente cupons **ESGOTADOS**, toca alerta sonoro no navegador e pode encaminhar cupons novos direto pro seu **Bot do Telegram**!

4. **🤖 Monitor Automático 24/7 + Alertas Grátis no Telegram:**
   - Cadastre peças com **teto de compra** e **preço médio de revenda**; o monitor roda em segundo plano e envia alertas no **Telegram** com preço, loja, lucro estimado e link direto.
   - Botão **⚡ Checar Todos Ativos** e guia passo a passo do `@BotFather` + detecção automática do `Chat ID`.

4. **🧮 Montador de PC & Calculadora de Lucro Líquido:**
   - Clique em **➕ Add PC** em qualquer resultado (ou adicione peças usadas manualmente) para montar o orçamento completo do PC.
   - Calcula custo total, frete, **taxa de plataforma** (PIX 0%, OLX Pay 10%, ML Clássico 12%, Shopee 14%, ML Premium 17%), **lucro líquido real (R$)** e **ROI (%)**, além de gerar um **anúncio pronto para copiar**!

5. **📊 Histórico Local de Preços (SQLite):**
   - Grava o menor preço e a mediana no arquivo `radar_hardware.db`, desenhando gráficos gratuitos de evolução de preço.

## Quando seu PC principal chegar

Clone o repositório (ou copie a pasta inteira `radar-hardware` junto com `radar_hardware.db`) e abra o `Iniciar_Radar.bat`.
