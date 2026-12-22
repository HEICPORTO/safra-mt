# Decisões do projeto

Registre aqui cada decisão com data e motivo. Ajuda na monografia depois. O resumo atual do projeto fica no documento `estado-do-projeto.md` (projeto do Claude).

| Data | Decisão | Motivo |
| --- | --- | --- |
| 2026-12-07 | Começar pela produtividade municipal de soja (IBGE PAM) | É a variável alvo e o maior risco: se a cobertura for ruim, o recorte muda |
| 2026-12-07 | Construir em fatia fina, do dado ao painel, deixando o cliente por último | Cada etapa termina em algo que roda; se faltar tempo, corta-se do fim |
| 2026-12-07 | Dados fora do Git; scripts reproduzem tudo | Reprodutibilidade e repositório leve |
| 2026-12-08 | Tudo na nuvem: Firebase + GitHub Actions, sem depender da máquina | Sistema sempre ativo e trabalho só pelo navegador, sem terminal |
| 2026-12-12 | Cobrir o Brasil todo | Mais valor e mais dados; o pipeline já é por município |
| 2026-12-15 | Nome Safra Brasil; mapa 3D; símbolo grão em pino; cores por posição (percentil) | Nome sem "MT"; cores por valor absoluto ficavam parecidas |
| 2026-12-15 | Cliente principal é o produtor; login por e-mail e senha; cadastro fazenda → talhões | Foco na necessidade de quem usa |
| 2026-12-17 | App Android primeiro, web aberta depois; hospedagem no Firebase Hosting | O produto não pode depender do Git; Pages grátis exige repositório público |
| 2026-12-19 | Hospedagem antes do NDVI | Base de publicação estável primeiro |
| 2026-12-19 | NDVI viável com Sentinel-2 via Earth Search (sem cadastro) | Teste no Actions: 12 imagens, 6 úteis, ~30 s por ponto |
| 2026-12-19 | Cadastro curto em 3 passos e painel personalizado; mapa vira "Explorar o Brasil" | O usuário vê só o que precisa |
| 2026-12-19 | Plano da safra com 6 blocos de pré-plantio (sugestão de uma colega) | Atender o que o cliente precisa planejar antes de plantar |

## Em aberto

- [ ] Orientador e prazos oficiais da UNEMAT
- [ ] Domínio próprio ou `safra-mt.web.app`
- [ ] NDVI por ponto com raio ou por polígono; coordenada de talhão real para validar
- [ ] Fonte e formato do ZARC
- [ ] Ajustar a janela de clima por região (Sul e Matopiba)
- [ ] Exigir login para ler previsões e tornar o repositório privado
