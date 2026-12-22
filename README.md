# Safra Brasil

Sistema de **previsão de produtividade de soja no Brasil** (começou por Mato Grosso e hoje cobre todos os estados produtores), construído com dados abertos, custo zero ou muito baixo e crescimento por etapas. Trabalho de Conclusão de Curso de Ciência da Computação (UNEMAT).

> **Status:** modelo, pipeline automático, banco, site com login, painel personalizado e cadastro de fazendas e talhões estão prontos e no ar. Em andamento: NDVI por talhão, Plano da safra (checklist de pré-plantio), alertas e app Android. Veja a [situação atual](#8-situação-atual).

---

## 1. O problema

A produtividade da soja (sacas por hectare, sc/ha) muda de safra para safra, principalmente por causa do clima. Quem planeja compra de insumos, armazenagem, logística e venda precisa de uma estimativa **antes** da colheita, e hoje as estimativas públicas saem tarde e em nível agregado.

## 2. A ideia

Prever a produtividade de cada **município** produtor de soja do Brasil a cada safra, a partir de:

- o histórico oficial de produtividade (IBGE);
- o clima da safra (chuva, temperatura, radiação);
- o vigor da vegetação visto por satélite (NDVI).

Sobre essa previsão municipal existe uma **camada do cliente**: o produtor cadastra sua fazenda e seus talhões (áreas de plantio), informa cultura e data de plantio, e o sistema mostra a previsão para a região dele e o acompanhamento da lavoura por satélite.

## 3. O que é validado e o que não é

| Parte | Situação científica |
|---|---|
| Previsão por **município** | Treinada e avaliada com dados públicos de verdade. É o núcleo do TCC. |
| Indicador por **talhão** (NDVI) | Mostra o vigor da lavoura comparado à média do município. **Não é previsão de produtividade**, porque não existe dado público de produtividade por talhão para validar. |

Essa separação é proposital e vai para a monografia como limitação e trabalho futuro.

## 4. Como o sistema funciona

```
  FONTES ABERTAS            PIPELINE (GitHub Actions)             BANCO               SITE
 ┌──────────────┐       ┌───────────────────────────────┐     ┌──────────┐     ┌──────────────┐
 │ IBGE (PAM)   │──────▶│ 1. coletar e limpar           │     │          │     │ painel web   │
 │ NASA POWER   │       │ 2. montar variáveis por safra │────▶│ Firestore│────▶│ mapa 3D      │
 │ INMET/CHIRPS │       │ 3. treinar e validar modelos  │     │ (previsões│     │ ranking      │
 │ NDVI (MODIS) │       │ 4. gerar previsões            │     │ cadastros)│     │ Minha fazenda│
 └──────────────┘       └───────────────────────────────┘     └──────────┘     └──────────────┘
                              roda sozinho, na nuvem                    Firebase Hosting + Auth
```

Ideia central: **o modelo não precisa ficar ligado o tempo todo**. Ele roda em lote, em horários agendados, e grava os resultados prontos no banco. O site só lê esses resultados, e por isso fica sempre no ar sem depender de computador pessoal.

## 5. Os dados

O que já foi coletado (etapa 1):

- **Fonte:** IBGE, Produção Agrícola Municipal (PAM), pela API SIDRA.
- **Recorte:** soja em grão, todos os municípios do Brasil, de 1974 a 2025, baixados por estado em blocos de 10 anos (a API do IBGE limita cada pedido a 100 mil valores).
- **Variáveis:** área plantada, área colhida, produção (t) e rendimento (kg/ha). A produtividade em sc/ha é kg/ha ÷ 60.
- **Resultado:** 3.019 municípios com soja em 27 UFs, dos quais 2.123 têm 15 safras ou mais (base para o modelo). Maiores produtores em número de municípios com série longa: RS, PR, SP, GO e MT.

Esse histórico é a **resposta que o modelo tenta prever** (a variável-alvo). Sozinho ele não basta para prever bem, porque diz *quanto* se produziu, mas não *por que* a safra foi boa ou ruim. Isso vem das próximas fontes:

| Fonte | O que entrega | Etapa |
|---|---|---|
| IBGE PAM | produtividade histórica por município (alvo) | 1 (feita) |
| NASA POWER (INMET e CHIRPS como reforço) | chuva, temperatura e radiação por safra (outubro a abril), de 1982 a 2025 | 2 |
| MODIS / Sentinel-2 | NDVI (vigor da vegetação) | 3 e 7 |
| MapBiomas, malhas do IBGE | onde há soja, limites municipais | 3 |

## 6. O modelo

1. **Referências simples primeiro:** média histórica e tendência linear. O modelo final precisa superá-las para justificar a complexidade.
2. **Modelos de aprendizado de máquina:** Ridge, Random Forest, XGBoost, LightGBM.
3. **Validação temporal:** treina com as safras passadas e testa na seguinte (leave-one-safra-out), nunca embaralhando o tempo.
4. **Métricas:** MAE, RMSE, MAPE e R².
5. **Incerteza:** intervalos de previsão, para o painel mostrar uma faixa e não um número único.

## 7. Arquitetura na nuvem (decisão)

| Peça | Serviço | Por quê |
|---|---|---|
| Código e agendamento | GitHub + GitHub Actions | roda a coleta e o treino sem máquina própria; gratuito em repositório público |
| Desenvolvimento | GitHub Codespaces | VS Code no navegador, sem instalar nada |
| Banco de dados | Firebase Firestore | previsões prontas e cadastros dos clientes; plano gratuito suficiente |
| Login | Firebase Auth | cada produtor vê só os próprios dados |
| Site | Firebase Hosting | site estático, sempre no ar |
| NDVI sob demanda | Cloud Run (etapa final) | só se necessário; exige conta de cobrança |

Descartados: Streamlit Community Cloud (hiberna após 12 h sem acesso) e Supabase gratuito (pausa após 1 semana sem uso).

## 8. Situação atual

| Etapa | O que é | Estado |
|---|---|---|
| 1 | Coleta e limpeza do IBGE (PAM) | **concluída** |
| 2 | Clima por município e safra (NASA POWER) | **concluída** (2.647 municípios) |
| 3 | Tabela de treino e modelos de referência | **concluída** |
| 4 | Modelos de ML, validação e incerteza | **concluída** |
| 5 | Previsões no Firestore, atualizadas toda segunda-feira | **concluída** |
| 6 | Site (mapa 3D, ranking), login, cadastro curto, painel personalizado, fazendas e talhões, app instalável (PWA) | **concluída** |
| 7 | NDVI por talhão | viabilidade confirmada (Sentinel-2); falta validar num talhão real |
| 8 | Plano da safra (6 blocos de pré-plantio) e alertas de clima e risco | a fazer |
| 9 | App Android (APK) e publicação na Play Store | a fazer |

Site no ar: **https://safra-mt.web.app** (Firebase Hosting, publicado automaticamente a cada alteração em `web/`).

### Resultado dos modelos de referência (etapa 3)

Teste nas safras de 2010 a 2025, 33.338 previsões, cada uma usando só os anos anteriores:

| Referência | Erro médio (MAE) | R² |
|---|---|---|
| Média de todas as safras anteriores | 13,1 sc/ha | -0,77 |
| Média das últimas 5 safras | 8,0 sc/ha | 0,12 |
| **Tendência linear** | **7,8 sc/ha** | **0,14** |

A tendência linear é a régua a bater. O erro é maior no Sul (RS ~11 sc/ha), onde as secas derrubam a safra, e menor em MT (~4 sc/ha). Isso indica onde o clima tem mais a explicar.

### Resultado dos modelos de aprendizado de máquina (etapa 4)

Mesmo teste (safras de 2010 a 2025, 33.338 previsões, sempre treinando só com o passado):

| Modelo | Erro médio (MAE) | R² |
|---|---|---|
| Tendência linear (referência) | 7,8 sc/ha | 0,14 |
| Ridge | 6,8 sc/ha | 0,37 |
| Random Forest | 6,6 sc/ha | 0,38 |
| LightGBM | 6,4 sc/ha | 0,42 |
| XGBoost | 6,4 sc/ha | 0,43 |
| **Conjunto (média dos quatro)** | **6,4 sc/ha** | **0,43** |

O conjunto reduz o erro em **18,6%** em relação à tendência linear e triplica o R². Em Mato Grosso o erro cai para cerca de 3,5 sc/ha; no Rio Grande do Sul, de 11,6 para 8,1 sc/ha.

Como funciona: o modelo prevê o **desvio em relação à tendência** de cada município (o clima explica o que a tendência não explica). As variáveis são clima por mês (chuva, temperaturas, radiação), anomalias do clima em relação às safras anteriores do próprio município, posição geográfica e as próprias tendências. Que mais pesa: temperatura máxima de fevereiro, chuva e radiação de dezembro (enchimento de grãos e início do ciclo).

**Incerteza:** o painel mostrará uma faixa e não um número só. O intervalo de 80% é calibrado com os erros das safras anteriores (conformal): nos testes, a safra real ficou dentro dele em 78% dos casos, com largura média de 19 sc/ha.

## 9. Estrutura do repositório

```
safra-mt/
├─ .github/workflows/    pipeline, atualização semanal, hospedagem, mapa, vídeo e testes
├─ src/safra/            código Python (config, pam, clima, modelo, aprendizado, publicar)
├─ scripts/              um script por etapa (01 IBGE ... 08 mapa, 09 teste de NDVI)
├─ tests/                testes automáticos
├─ web/                  site e app (index.html, cadastro.js, sw.js, manifest, ícones)
├─ firebase/             regras de acesso do Firestore
├─ firebase.json         configuração da hospedagem
├─ docs/                 decisões do projeto e roteiro do vídeo
└─ data/processed/       resultados de cada etapa (guardados no Git pelo pipeline)
```

## 10. Como rodar

**Sem instalar nada:** em **Actions**, escolha **Pipeline completo** e clique em **Run workflow**. Ele baixa o IBGE, baixa o clima, calcula os baselines, treina os modelos e gera as previsões; os resultados aparecem em `data/processed/`. O workflow **Atualizar previsão** roda sozinho toda segunda-feira e grava no Firestore.

**No Codespaces:** em **Code → Codespaces → Create codespace on main**; depois, no terminal:

```bash
python scripts/01_baixar_pam.py
python scripts/02_baixar_clima.py
python scripts/03_baselines.py
python scripts/04_modelos.py
python scripts/05_modelos_por_fase.py
python scripts/06_prever_safra_atual.py
pytest
```

## 11. Segurança

- A chave do Firebase (conta de serviço) existe **somente** como GitHub Secret `FIREBASE_SERVICE_ACCOUNT`. Nunca vai para o código, para o chat ou para pastas sincronizadas.
- A chave `apiKey` que aparece em `web/index.html` é a chave pública do app web (não é segredo); a proteção está nas regras do Firestore (`firebase/firestore.rules`): cada usuário lê e escreve só `usuarios/{uid}/**`.
- Pendente antes do lançamento público: exigir login também para ler as previsões e deixar o repositório privado.

## 12. Limitações conhecidas

- Dados do IBGE saem com atraso e municípios novos (emancipados) têm série curta.
- A janela de clima (outubro a abril) é a mesma para todo o país; o ciclo da soja varia por região (Sul e Matopiba), e isso será ajustado por região na modelagem.
- Previsão por talhão não é validada (ver seção 3).
- Os resultados dependem da qualidade do clima e do NDVI disponíveis por safra; na época das chuvas as nuvens deixam só parte das datas de satélite utilizáveis.
- O Plano da safra registra e lembra; recomendações agronômicas são do profissional do cliente.

## 13. Fontes

IBGE/SIDRA (PAM, tabelas 1612 e 5457), NASA POWER, Sentinel-2 (Earth Search/AWS). Em avaliação: ZARC (MAPA), SoilGrids, INMET, CHIRPS, CEPEA.

## Licença

MIT. Veja [LICENSE](LICENSE).
