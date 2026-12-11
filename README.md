# Radar Hardware BR v2.0 ⚡

Ferramenta **100% gratuita, local e ultraleve** (~35 MB de RAM, zero dependências externas além do Python 3.12) feita sob medida para **garimpo, montagem e revenda de peças de PC e informática**.

## Como iniciar

Dê dois cliques em **`Iniciar_Radar.bat`** (ou rode `python app.py --open`).
O painel abrirá automaticamente em **http://127.0.0.1:8765**.

## Recursos principais

1. **🔍 Buscador Manual em 10 Fontes Confiáveis ao Vivo:**
   - **Lojas diretas de Hardware/Tech:** **KaBuM!** (preço PIX + OpenBox), **Guerra Digital** (preço PIX + estoque), **CiaPC**, **WAZ Hardware**, **Ibyte**, **Fujioka** e **Carrefour**.
   - **Agregadores & Promos:** **Buscapé** e **Zoom** (agregando Amazon, Mercado Livre, Magazine Luiza, Casas Bahia, Shopee e Fast Shop) + **Gatry Promoções**.
   - **Filtros inteligentes de hardware:** *"Só peça avulsa"* (oculta PC Gamer Completo, Notebooks e acessórios), *"Modelo exato"* (evita misturar `4060` com `4060 Ti` ou `5600` com `5600G/X`), filtro por loja e anti-lixo (*sucata, defeito, caixa vazia*).

2. **♻️ Seção Dedicada de Usados & Seminovos (1 Clique):**
   - Sempre visível no topo da busca (e em cada peça monitorada), pré-filtrada pelo seu termo e faixa de preço:
   - **Amazon Quase Novo** (Menor Preço e Relevância — itens *Usado Como Novo / Muito Bom* vendidos pela Amazon), **Mercado Livre Usados** (Menor Preço e **Publicados Hoje**), **OLX** (por UF e mais recentes), **Facebook Marketplace** e **KaBuM! OpenBox**.

3. **🤖 Monitor Automático 24/7 + Alertas Grátis no Telegram:**
   - Cadastre peças com **teto de compra** e **preço médio de revenda**; o monitor roda em segundo plano e envia alertas no **Telegram** com preço, loja, lucro estimado e link direto.
   - Botão **⚡ Checar Todos Ativos** e guia passo a passo do `@BotFather` + detecção automática do `Chat ID`.

4. **🧮 Montador de PC & Calculadora de Lucro Líquido:**
   - Clique em **➕ Add PC** em qualquer resultado (ou adicione peças usadas manualmente) para montar o orçamento completo do PC.
   - Calcula custo total, frete, **taxa de plataforma** (PIX 0%, OLX Pay 10%, ML Clássico 12%, Shopee 14%, ML Premium 17%), **lucro líquido real (R$)** e **ROI (%)**, além de gerar um **anúncio pronto para copiar**!

5. **📊 Histórico Local de Preços (SQLite):**
   - Grava o menor preço e a mediana no arquivo `radar_hardware.db`, desenhando gráficos gratuitos de evolução de preço.

## Quando seu PC principal chegar

Clone o repositório (ou copie a pasta inteira `radar-hardware` junto com `radar_hardware.db`) e abra o `Iniciar_Radar.bat`.
