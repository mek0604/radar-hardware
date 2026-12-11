# Radar Hardware BR ⚡

Ferramenta **100% gratuita, local e ultraleve** (< 25 MB de RAM, zero dependências externas além do Python 3.12) feita sob medida para **garimpo e revenda de peças de PC e informática**.

## Como iniciar

Dê dois cliques em **`Iniciar_Radar.bat`** (ou rode `python app.py --open`).
O painel abrirá automaticamente em **http://127.0.0.1:8765**.

## O que ela faz

1. **Buscador Manual Multi-Loja (tempo real):**
   - Consulta em paralelo **KaBuM! (preço PIX)**, **Buscapé** e **Zoom** (agregando Amazon, Mercado Livre, Magazine Luiza, Casas Bahia, Shopee e Fast Shop), **WAZ Hardware** e **Gatry Promoções**.
   - **Filtro inteligente de hardware ("Só peça avulsa"):** remove automaticamente *PC Gamer completo*, *Notebooks*, *suportes*, *adaptadores*, *sucata/defeito* e *caixas vazias* que poluem o menor preço.
   - **Calculadora de Margem de Revenda:** calcula lucro bruto e margem (%) em cima da sua estimativa de revenda (ou da mediana do mercado).
   - **♻️ Garimpo de Usados & Seminovos:** seção dedicada com links pré-filtrados por sua faixa de preço para **Amazon Quase Novo** (Usado Como Novo / Muito Bom vendidos pela Amazon), **Mercado Livre Usados** (Menor Preço e **Publicados Hoje**), **OLX** (com UF e ordenação por mais recente), **Facebook Marketplace** e **KaBuM! OpenBox**.
   - **Radar Direto em 1 Clique:** também abre **Mercado Livre**, **Shopee**, **Amazon BR**, **Keepa BR**, **Pichau**, **Terabyte** e **Pelando**.

2. **Monitor Automático + Alertas Grátis no Telegram:**
   - Cadastre peças com seu **teto de compra** e **preço médio de revenda**.
   - Enquanto o servidor estiver aberto, o monitor verifica automaticamente em segundo plano e envia alerta instantâneo no seu **Telegram** quando surgir oferta nova ou queda de preço dentro do seu teto.
   - Na aba **⚙️ Telegram & Filtros**, há o passo a passo completo para criar seu bot grátis no `@BotFather` e detectar o `Chat ID` automaticamente.

3. **Histórico Local de Preços (SQLite):**
   - Cada busca e checagem grava o menor preço e a mediana no arquivo local `radar_hardware.db`, gerando gráficos gratuitos de evolução de preço.

4. **Extensão para Firefox (e Chrome/Edge) — OLX, Facebook Marketplace, ML e Shopee:**
   - **No Firefox (`extensao-firefox/`):** abra `about:debugging#/runtime/this-firefox` → clique em **Carregar extensão temporária...** → selecione o arquivo `manifest.json` dentro da pasta `extensao-firefox`. *(No Firefox comum, extensões locais sem assinatura precisam ser recarregadas ao reabrir o navegador.)*
   - **No Chrome/Edge (`extensao-chrome/`):** abra `chrome://extensions` (ou `edge://extensions`), ative **Modo do desenvolvedor** e clique em **Carregar sem compactação** apontando para `extensao-chrome`.
   - Risca anúncios com defeito/sucata, destaca ofertas abaixo do seu teto em verde e adiciona botão **⚡ Salvar no Radar** (com envio opcional pro Telegram).

## Quando seu PC principal chegar

Basta copiar a pasta inteira **`radar-hardware`** (incluindo o arquivo `radar_hardware.db` com seus monitores, histórico e configurações) para o computador novo e abrir o `Iniciar_Radar.bat`!
