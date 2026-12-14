

## P0-AUTH-CLOSE-GATE — DEV rollout status

Attachment/invoice transaction guards, the outbox email retry UI and
reconciliation CLI are implemented for DEV review. This does not authorize
production activation: object policy enforcement stays off by default.
Validation evidence and any unresolved limitations belong to the change ZIP.

### P0-AUTH-FINAL — outbox DEV, ativação pendente (2026-11-11)

Migração **aditiva exclusiva de DEV** `os_effect_outbox` com backup, lease,
reconciliação e publicação pós-commit. Revalidações e transações compartilhadas
foram ampliadas em escritores de OS. Não é certificação de TOCTOU totalmente
fechado: arquivos removidos/rotacionados, reenvio legado e fluxos restantes
precisam ser cobertos antes de aprovar a flag. `AUTOSEG_OBJECT_POLICY_ENFORCEMENT`
permanece `0`. Consultar `docs/operations/OBJECT_POLICY_ROLLOUT.md` e o
`BLOCKED.md` desta entrega; não habilitar na MAIN.

# Roadmap vigente

**Atualizado:** 2026-11-19
**Versão:** `9.6.0-dev.73`
**Branch:** `dev` (promoção para `main` pendente)
**Foco:** produção do AUTOSEG. Arquitetura genérica e outros toolkits ficam
para depois.

> **Direção registrada em 2026-11-10:** o AUTOSEG terá **um site, um link e um
> login**, com conta/vínculo/contexto e política por objeto. O AUTOSEG é a
> primeira prestadora de serviço do ecossistema Officina; Officina Web/GTK são
> extrações posteriores. Ver
> [`planning/UNIFIED_SITE_AND_OBJECT_PERMISSIONS.md`](planning/UNIFIED_SITE_AND_OBJECT_PERMISSIONS.md)
> e [`planning/OFFICINA_WEB_AND_GTK.md`](planning/OFFICINA_WEB_AND_GTK.md).

> **Decisão registrada em 2026-11-11 — unificação real, sem fallback:** o
> portal antigo do cliente na 8765 **não** será mantido como fallback. Não
> haverá flag, shim, adaptador permanente ou caminho paralelo para preservar
> `servidor_web.py` ou código legado. Rotas antigas que ainda forem contrato
> público recebem redirect explícito com prazo de remoção; as obsoletas são
> removidas. O rollback é por deploy/git, não por fallback em runtime.

## P0-AUTH — gate de autorização ainda aberto

Reabertura pendente restrita a admin nas duas modalidades de flag e revalidada
em transação; alguns writers já recebem guardas transacionais. Permanecem
operações de OS com múltiplas transações e efeitos externos, portanto a
ativação de `AUTOSEG_OBJECT_POLICY_ENFORCEMENT` não foi autorizada.

## Concluído

### Identidade, login e sessões (5.1–5.5)

- **5.1 — accounts:** schema opt-in `accounts`, `account_identifiers`,
  `account_links` e `login_policy`; migração legada idempotente com `dry_run`.
- **5.2 — auth:** autenticação por e-mail, CPF, telefone ou nametag, com
  fallback legado e mensagens sem enumeração.
- **5.3 — sessão:** `web_session` em memória com TTL, token/CSRF, revalidação e
  revogação; depois, SQLite durável atrás de `AUTOSEG_WEB_SESSION_DURABLE`.
- **5.4 — rota:** primeira rota unificada, ainda provider-only; o cliente
  entrou na 6.1 e a rota final foi consolidada em `/login`.
- **5.5 — compatibilidade:** logout, reset de senha, desativação, arquivamento e
  mudança de papel revogam as sessões; rollback por flag.
- **Rota final:** `/login` é a única tela de entrada; `/entrar` foi removida e
  responde `404`. Com a flag desligada, `/login` serve o formulário antigo do
  prestador como rollback.
- **Tela:** o login unificado reutiliza o split-screen do AUTOSEG, com campo
  único “E-mail, CPF ou telefone”, e não o card genérico.
- **GTK:** o botão/menu **Sair** agora revoga o token no servidor, limpa a
  sessão salva e volta ao login.

### Officina Web (6.1–6.4)

- **6.1 — shell e cliente:** uma shell web, home do cliente e login para os dois
  papéis.
- **6.2 — papéis e permissões:** papéis de cliente, `work_item_access`,
  `/contas`, extração de `os_commands` e a flag independente
  `AUTOSEG_OBJECT_POLICY_ENFORCEMENT`, desligada por padrão.
- **6.3 — sessão e contexto:** `SessionContext`, `/api/v1/desktop/me` com
  permissões, navegação do GTK por permissão e sessão durável opt-in.
- **6.4 — shell única:** a mesma chrome, a mesma raiz e uma única tabela de
  navegação para topo e sidebar; `/cliente` virou alias e “Em rota” é um módulo
  client-only.
- **Banco DEV:** 9 contas, 9 vínculos, `ready=True`; backup anterior à migração
  preservado.

### Ainda não é produção

As flags continuam desligadas por padrão. A ativação em produção depende das
decisões abaixo, não apenas do código integrado:

- `AUTOSEG_UNIFIED_LOGIN`;
- `AUTOSEG_OBJECT_POLICY_ENFORCEMENT` — bloqueada pelo TOCTOU entre autorização
  e writer;
- `AUTOSEG_WEB_SESSION_DURABLE` — decisão de produção pendente.

## Agora — P0

> **Estado:** o código do P0-AUTH está completo para DEV em
> `feat/p0-auth-close-gate` (`fafcd8e`, 724 testes). O que resta é homologação
> DEV, migração da outbox e ativação controlada. Ver
> [`operations/P0_AUTH_DEV_FREEZE.md`](operations/P0_AUTH_DEV_FREEZE.md).

1. **Unificação real dos portais — concluída no código**
   - `run_site()` serve uma única origem; `servidor_web.py`/`ServidorPortal` e a
     porta 8765 saíram do caminho de execução;
   - `/login` atende prestador e cliente na mesma shell (`officina_web`,
     `client_web`, `client_service`);
   - falta apenas a ativação do login unificado (`AUTOSEG_UNIFIED_LOGIN`) e a
     remoção do caminho legado, tratados como item próprio;
2. **Fechar a numeração de OS na MAIN**
   - ensaiar a migração em cópia da MAIN;
   - backup, janela de manutenção e smoke;
   - manter aliases para links, PDFs e e-mails antigos;
   - não reescrever documentos já publicados.
3. **Homologar o gate de autorização por objeto**
   - rodar a branch no DEV 8866 com a outbox instalada;
   - validar o smoke de OS, anexos, PDF, e-mail e rollback;
   - ensaiar a migração da outbox em cópia da MAIN;
   - decidir a ativação de `AUTOSEG_OBJECT_POLICY_ENFORCEMENT` em produção.
4. **Decidir a sessão durável em produção**
   - retenção, revogação entre processos, backup do SQLite de sessões;
   - manter `AUTOSEG_WEB_SESSION_DURABLE` desligada até a decisão.
5. **Consolidar a API/contrato do desktop**
   - manter a paridade do prestador entre GTK, site e API;
   - preparar os endpoints client-safe que a peça 6.5 vai consumir.

## Fila da DEV — 2026-12-05

**Base:** `dev @ 750d23f`; `main` em `7c0ee08`; nura em `7c0ee08`. `dev` está à
frente de `main`/nura até a auditoria e o deploy.

### Feedbacks abertos

| ID | Escopo | Estado | Observação |
|---|---|---|---|
| **FB-0069** | `/os` | Pendente na DEV | Parcelamento: checkbox + quantidade de parcelas; Parcela 1 aparece na conclusão e cada parcela seguinte só é liberada após o recebimento da anterior. **Bloqueado** aguardando aprovação do schema/contabilidade proposto em `SCHEMA_CHANGE.md`; não altera o escritor Step 0. |

FB-0070 (#170) e FB-0063 foram fechados neste ciclo. FB-0069 permanece uma
feature e não deve ser implementado sem aprovação explícita do schema e das
regras contábeis.

### Fechado neste ciclo

```text
FB-0070  toolbar Web removida; /os e ticket no layout nativo (#170)
FB-0063  máscara por usuário no financeiro pessoal (tabela aditiva)
FB-0064  PDF/ícone bounded + build_branding.py
FB-0065  rascunho web antigo não sobrepõe OS mais nova
FB-0066  GTK edita Solicitação original/Diagnóstico/Serviço/Resultado
FB-0067  admin anexa nota fiscal em OS de outro responsável
FB-0068  scroll/aba do financeiro preservado após recebimento
```

### Follow-ups antes da produção

```text
revisão legal/privacidade dos registros de feedback
teste ao vivo da IA com o provedor configurado
definir quem recebe e triagem os feedbacks em cada instalação
job de retenção das aberturas e eventos de telemetria
revisar regex de anonimização com texto real em português
```

### Produção — 2026-11-19

`main` e nura promovidos para `7c0ee08` por fast-forward, sem parar o túnel.

```text
backup      /home/s10/backups/pre-upgrade-20261119-101513
            snapshot SQLite quick_check=ok; código+dados completos;
            config Gmail; SHA256
túnel       cloudflared-quick ativo, PID 7023, sem restart
serviços    somente autoseg-main e autoseg-api reiniciados; ambos ativos
web         /, /login, /static/portal.js (marcador novo), /icone.png 71 KB,
            /logo.png 48 KB -> 200
pdf         OS 24 (9 fotos) regenerada em 2,5 MB (antes 5,97 MB)
banco       61 tabelas, 41 OS, 475 clientes, quick_check=ok
gmail       refresh do token OK (escopo gmail.send)
```

Pendente de smoke autenticado: login real, salvar OS e download HTTP do PDF.

### Próximo gate de release

```text
auditar auth, OS, dados, PDF/outbox e artefatos remotos
smoke autenticado Web + GTK 360/600/1200
nura: kernel CVE-2026-98432 + NF_TABLES + firewall
Cloudflare: named tunnel + Access + token rotation
GitHub: main branch protection
```

## Próximo — 6.5 Cliente no GTK (remote-only)

**Objetivo:** permitir que uma conta cliente entre no app GTK e veja apenas os
próprios dados, reutilizando autenticação, sessão e política do site, sem
duplicar regra de negócio no widget.

**Status:** não iniciado. O código do gate P0-AUTH está completo para DEV em
`feat/p0-auth-close-gate` (`fafcd8e`), mas a homologação DEV e a migração da
outbox para a MAIN ainda não aconteceram.

**Depende de:** homologação do P0-AUTH em DEV e decisão de migração da outbox.
É a prova de modularidade do GTK, não um segundo portal.

**O que falta:**

1. **Login desktop de cliente** — `/api/v1/desktop/login` hoje usa
   `prestador_auth` e devolve `prestador`. Precisa aceitar cliente via
   `auth.authenticate` e devolver o contexto.
2. **Sessão desktop genérica** — `desktop_sessoes` só guarda `prestador_id`, e
   `Sessao` é provider-centric. Precisa de conta/identidade, tipo, cliente/org,
   papel e permissões.
3. **API desktop client-safe** — `/api/v1/desktop/me` força provider e as rotas
   são de prestador. No MVP, faltam home e próprias OS com autorização no
   serviço; documentos/PDF e solicitações ficam para a 6.6.
4. **UI GTK de cliente** — o login diz “E-mail do prestador” e a `Janela` monta
   as páginas do prestador. Falta uma projeção cliente com navegação reduzida e
   sem financeiro/administração.
5. **Modo local** — o modo local do GTK também é provider-only. No MVP, o
   cliente fica **remote-only**; modo local é uma decisão posterior.
6. **Permissões e testes negativos** — cliente só vê as próprias OS/documentos;
   rotas de prestador devem responder `403`; testar troca de papel,
   desativação, revogação e logout.
7. **Rollout** — flag própria, smoke manual e rollback; nada de cliente no GTK
   em produção antes da revisão humana.

**MVP aceitável:** login remoto de cliente, `/me` com contexto cliente, home
somente leitura com as próprias OS, logout e bloqueio total das rotas de
prestador.

**Fora do MVP:** pedido de serviço, documentos/PDF, “Em rota”, financeiro,
modo local e paridade visual completa. Esses itens ficam para a 6.6.

A análise detalhada, decisões e critérios de aceite estão em
[`planning/GTK_CLIENT_MODE.md`](planning/GTK_CLIENT_MODE.md).

## English code + pt_BR locale (architecture track)

**Regra:** inglês para código/plataforma; português para conteúdo legal/fiscal
brasileiro e para o que o usuário vê. Detalhes em
[`planning/ENGLISH_MIGRATION_PLAN.md`](planning/ENGLISH_MIGRATION_PLAN.md) §2.1.

Ordem:

1. congelar novos identificadores em português; código, testes, docs de
   desenvolvedor e mensagens de commit em inglês;
2. catálogo `pt_BR` para UI/PDF/e-mail; documentos legais podem manter o texto
   português como fonte canônica;
3. extrair o domínio brasileiro para `flavors/autoseg/br/`:
   `tax_id` (CPF/CNPJ), `address` (CEP), `payments` (PIX/boleto), `fiscal`,
   `legal`; promover para `workaholic/locales/pt_BR/` quando houver um segundo
   consumidor;
4. renomear módulos de baixo risco apenas quando forem tocados; sem rename em
   massa;
5. **nota fiscal** como feature de locale: porta inglesa
   `FiscalDocumentIssuer` + adaptador `pt_BR` (NF-e/NFS-e, códigos
   municipais, ISS/ICMS, certificado); o núcleo genérico não conhece regra
   fiscal brasileira;
6. docs de desenvolvedor em inglês; guias de usuário em português.

Aceite: código genérico novo em inglês; locale isolado; rotas, colunas, env
vars e launchers antigos compatíveis; nenhuma mudança de idioma visível ao
usuário; testes verdes. Sem rename em massa e sem misturar rename com migração
de dados.

## Prioridade — MAF ⇄ AUTOSEG read interface

**Registrado em 2026-11-14.** O Meu Auto Financeiro deixa de abrir `dados.db`
diretamente e passa a consumir uma interface de leitura versionada. A migração
precisa ser **invisível ao usuário**: mesmos valores, mesmo fluxo de vínculo,
mesmas mensagens, sem nova configuração ou tela.

- inventário de dependências, evidência da produção e contrato de paridade em
  [`planning/MAF_AUTOSEG_READ_INTERFACE.md`](planning/MAF_AUTOSEG_READ_INTERFACE.md);
- alvo **`/api/v2`**, não `/api/v1`: a v1 tem forma de tabela, não tem troca de
  credencial por token e não tem snapshot de consistência; remendar a v1 deixaria
  dívida permanente. Contrato em
  [`planning/API_V2.md`](planning/API_V2.md);
- a interface financeira `/api/v1` já existe e é somente leitura, por prestador,
  com token revogável e auditoria de acesso;
- posição: **P1**, logo após a fila A5 (A5b, A5c) e antes da extração Workaholic;
  primeiro passo executável é só o contrato da v2 (OpenAPI + fixtures de
  paridade), sem handler;
- ganho: o MAF deixa de precisar de acesso ao arquivo do banco e o AUTOSEG pode
  voltar a negar acesso de escrita ao diretório de dados.
- **client grants e capabilities (P1):** autoridade é a concessão da sessão, não
  o papel nem a superfície. Cada cliente (`gtk`, `web`, `api`) recebe um teto de
  capabilities; o papel vira um pacote; a sessão carrega `client_app`
  (asserido pelo tipo de token) e o conjunto efetivo. Permite “admin no GTK e
  funcionário no site” sem exceção de superfície. Depende do surface registry e
  do item anterior. Contrato em
  [`planning/CLIENT_GRANTS_AND_CAPABILITIES.md`](planning/CLIENT_GRANTS_AND_CAPABILITIES.md).
- **Armazenamento de arquivos relativo ao data root (P1):** o banco guarda
  caminhos absolutos em `os_anexos.caminho`, `os_documentos.caminho` e
  `os_notas_fiscais.caminho` (163 linhas hoje). Cada mudança de usuário, home ou
  disco exige um `UPDATE` de remapeamento — foi o custo das duas migrações de
  hoje. Alvo: gravar caminhos relativos (`anexos_os/<arquivo>`) e resolver
  contra `AUTOSEG_BASE` na leitura, com raiz neutra (`/srv/autoseg`, sem nome de
  usuário em unit). Primeiro passo: resolvedor em modo leitura + migração em
  cópia + testes de path traversal. Contrato em
  [`planning/RELATIVE_FILE_STORAGE.md`](planning/RELATIVE_FILE_STORAGE.md).
- **Admin apenas no desktop, por usuário (P1):** configuração por conta, não
  regra de superfície. O vínculo admin ganha `scope` (`all` | `desktop`) e o
  `Principal` carrega `client_app` asserido pelo tipo de token; a web resolve
  como funcionário, o GTK como admin. Depende de client grants. A paridade de
  funcionalidades continua obrigatória: só o papel muda. Ver
  [`SURFACE_PARITY.md`](SURFACE_PARITY.md) e
  [`planning/CLIENT_GRANTS_AND_CAPABILITIES.md`](planning/CLIENT_GRANTS_AND_CAPABILITIES.md).
- **Auditoria completa e visão de atividades (P1):** o registro existe em
  `portal_auditoria`, `os_eventos` e `v9_historico_clientes`, mas é só escrita:
  não há consulta, o ator aparece ora como id, ora como nome, faltam senha,
  concessão/revogação de admin, desativação e mesclagem, e não há
  append-only. Alvo: um único `log_action(principal, ação, alvo, before/after)`
  gravado na mesma transação, com `actor_role` e `client_app`; visão de
  atividades por usuário/cliente no Web e no GTK; depois cadeia de hash. Também
  é o que torna auditável o “admin apenas no desktop”. Contrato em
  [`planning/AUDIT_AND_ACTIVITY.md`](planning/AUDIT_AND_ACTIVITY.md).
- **Firewall do host nura (P1, segurança operacional):** o kernel do Wi-Fi
  (release `s10-wifi-v4`) não tem `CONFIG_NF_TABLES`; o `nf_tables.ko` de outra
  build falha com `Exec format error`, então `nftables.service` está mascarado e
  o host não tem filtro. Os serviços escutam em `127.0.0.1` e a entrada é o
  túnel, mas é uma única barreira e sem defesa em profundidade. Correção:
  reconstruir o kernel com `NF_TABLES` e expressões mínimas, instalar como
  entrada de teste, aplicar política default-deny e verificar Wi-Fi + serviços +
  SSH. Contrato em
  [`operations/NURA_KERNEL_AND_FIREWALL.md`](operations/NURA_KERNEL_AND_FIREWALL.md).
- **Arquitetura do Meu Auto Financeiro (P2, documentação):** o MAF deixa de ler
  o banco do AUTOSEG e passa a ter núcleo próprio, contrato HTTP versionado,
  CLI, contrato de UI (GTK/Qt/Swift/Compose), ledger canônico e adaptadores
  substituíveis para bancos e importação (OFX/CSV). Foco atual: finanças
  pessoais e familiares; empresa depois, como modo do mesmo núcleo. Herda de
  Officina o que funciona (autoridade no servidor, capacidades, auditoria,
  caminhos relativos) e não herda o acesso direto ao SQLite. Só documentação.
  Contrato em [`planning/MAF_ARCHITECTURE.md`](planning/MAF_ARCHITECTURE.md).
- **Party types declarados como dados (último da lista):** `tipo_pessoa` aparece
  61 vezes em 17 arquivos e `Jurídica` é ramificado em 29 lugares; declarar
  campos, cardinalidade de vínculos e papéis por capacidade troca os ramos por
  uma declaração + um motor genérico. Invariante (parte bem formada) e
  autorização (quem pode agir) ficam separados de propósito. Primeiro passo:
  declaração + relatório em modo sombra, sem enforcement.
  **Escopo maior que PJ:** o Tier 2 (formato declarado) continua em Python e
  deve cobrir também status de OS, tipos de documento, composição e ações de
  superfície — a mesma pergunta vale para qualquer módulo. O Tier 3
  (comportamento declarado) fica para a reescrita em Rust, que é também a
  varredura natural por outras regras embutidas. As declarações são o contrato
  que consumidores Officina leem, sem importar Python do AUTOSEG. Contrato em
  [`planning/PARTY_AND_REPRESENTATION_MODEL.md`](planning/PARTY_AND_REPRESENTATION_MODEL.md).

## Depois

- **6.6 — paridade cliente no GTK:** solicitações, documentos/PDF, “Em rota”,
  modo local (se aprovado) e paridade com o site;
- **modos local/sync/serverless:** presets de `storage`/`transports`/`authority`,
  autoridade por entidade, version vectors, journal append-only e transportes
  LAN/relay; ver
  [`planning/LOCAL_SYNC_MODES_ANALYSIS.md`](planning/LOCAL_SYNC_MODES_ANALYSIS.md);
- **relay/auxiliary nodes (opt-in):** own orders, company metadata without
  PDFs/images, or full media; off by default, consent, quotas and revocation
  (a relay only forwards ciphertext it cannot read, so it gains nothing
  directly and must never be enabled implicitly);
- **centralization profiles and change disclosure:** approval, visibility and
  authority per change class, with a legal floor the profile cannot cross;
  planned in
  [`planning/CENTRALIZATION_AND_CHANGE_DISCLOSURE.md`](planning/CENTRALIZATION_AND_CHANGE_DISCLOSURE.md);
- sincronização híbrida com servidor como autoridade de numeração, financeiro e
  estoque (somente no modo com servidor);
- backup/restauração verificados;
- revisão externa dos módulos de dinheiro, autenticação, permissões, schema e
  migração;
- primeiros ciclos de revisão com IA externa registrados em `docs/reviews/`;
- protocolo de trabalho genérico: vocabulário, fluxo configurável e requisitos
  de conclusão por flavor; planejamento em
  [`planning/WORK_PROTOCOL_TERMINOLOGY_AND_WORKFLOW.md`](planning/WORK_PROTOCOL_TERMINOLOGY_AND_WORKFLOW.md);
- Workaholic como motor real, uma fatia por vez;
- app GTK genérico e flavor AUTOSEG;
- CLI;
- clientes móveis/PWA;
- Qt, WinUI, Jetpack Compose e SwiftUI **somente** se o núcleo e o contrato de
  aplicação estiverem estáveis;
- sync LAN e P2P/WAN apenas depois de servidor central estável;
- **Rust:** reescrita ampla do núcleo/protocolo atrás de contrato, testes de
  conformidade e protocolo v0; UIs continuam nativas/web. `p2panda` e outras
  bibliotecas P2P em Rust são candidatas a avaliar, não dependências atuais;
  ver [`planning/VISAO_MULTICLIENTE_LOCAL_FIRST.md`](planning/VISAO_MULTICLIENTE_LOCAL_FIRST.md)
  §6.3.

## Roadmap — notificações e mensagens (não implementado)

**Registrado em 2026-12-14. Planejamento apenas; nenhuma alteração de schema,
rota ou comportamento autorizada por esta entrada.**

- **Central de notificações no site:** avisos para prestadores e clientes na
  mesma conta/site (portal do prestador, loja, `Minha conta` e acompanhamento).
- **Avisos de status da OS para o cliente:** mudanças relevantes como OS
  cancelada, pendente, em andamento ou concluída; para o prestador, novos
  chamados, atribuições e pendências.
- **Mensagens diretas do prestador/admin para o cliente:** texto livre para
  avisos operacionais, por exemplo telefone inexistente ou errado, endereço
  incompleto ou necessidade de confirmação antes do atendimento.
- **Escopo futuro:** caixa de entrada com estado lido/não lido, registro de
  autoria/data, opção de canais adicionais (site, WhatsApp/e-mail) e regras de
  retenção/privacidade. Não confundir com o feedback do prestador
  (`docs/features/FEEDBACK_PORTAL.md`), que é prestador → admin.
- **Decisões pendentes antes de implementar:** modelo de eventos/outbox,
  permissões de envio, vínculo com conta semi/full e OS, canais de entrega,
  custos e revisão LGPD.
- **Status:** planejado para depois da consolidação atual do site e do P0-AUTH.

## Fora de escopo por enquanto

- reescrever tudo de uma vez;
- 20 GUIs em 20 toolkits;
- sincronizar `dados.db` como arquivo;
- trocar SQLite por Postgres sem dor real;
- publicar na MAIN sem revisão humana externa para mudanças N3/N4;
- criar um segundo portal de cliente dentro do GTK;
- manter o portal antigo do cliente na 8765 como fallback, ou criar
  flag/shim/caminho paralelo para preservar código legado.

## Critério para avançar

Uma fase só termina com teste automatizado, smoke manual descrito, backup e
rollback quando houver dados, e documentação atualizada. O estado detalhado
está em [`HANDOFF.md`](HANDOFF.md).
