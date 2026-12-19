# Nexus SDK

SDK Python para criar, testar e empacotar automações que rodam no Nexus Agent.

Ele oferece uma forma padronizada de escrever bots com entrada tipada, logs estruturados, acesso a credenciais, execução local e empacotamento versionado para publicação no painel.

## Instalação

Para usar sempre a versão mais recente publicada no GitHub:

```bash
python -m pip install git+https://github.com/NexusOrchestrator/nexus_sdk.git
```

Depois que a tag `v0.5.0` estiver publicada, use o comando abaixo. Até lá, instale a partir do código local e use esse ambiente para testar os templates. O comando `nexus venv` e o `requirements.txt` gerado dependem da tag pública.

```bash
python -m pip install git+https://github.com/NexusOrchestrator/nexus_sdk.git@v0.5.0
```

Para desenvolvimento local dentro do monorepo:

```bash
python -m pip install -e ./apps/sdk
```

## Módulos opcionais de automação

O SDK principal não instala bibliotecas de navegador, planilhas nem componentes Windows. No `requirements.txt` do bot, adicione os extras necessários à linha do SDK, por exemplo:

```text
nexus-sdk[web,excel,email] @ https://github.com/NexusOrchestrator/nexus_sdk/archive/refs/tags/v0.5.0.zip
```

Para desenvolvimento no monorepo: `python -m pip install -e './apps/sdk[web,excel,email]'`.
Depois execute `nexus venv --install-requirements` no projeto. O Agent instala as dependências do pacote e, quando vê `[web]`, também prepara o Chromium no cache da VM. Firefox/WebKit exigem instalação separada dos respectivos navegadores.

| Extra | Import principal | Ambiente |
|---|---|---|
| `web` | `from nexus_sdk.web import Browser` | Windows, Linux, macOS; Playwright; localizadores `role`, `label`, `text`, `test_id`, `css` e `xpath` |
| `excel` | `from nexus_sdk.excel import Spreadsheet` | `.xlsx` e `.xlsm`; openpyxl |
| `email` | `from nexus_sdk.email import send_mail, read_mail` | SMTP/IMAP sobre TLS; biblioteca padrão |
| `desktop` | `from nexus_sdk.desktop import DesktopApp` | Apenas Windows, sessão interativa; pywinauto |
| `sap` | `from nexus_sdk.sap import SapGui` | Apenas SAP GUI para Windows; scripting habilitado |

Exemplos curtos:

```python
from nexus_sdk.web import Browser
from nexus_sdk.excel import Spreadsheet

with Browser() as browser:
    page = browser.open("https://exemplo.com")
    page.fill("Usuário", "teste")
    page.click("Entrar")

book = Spreadsheet.create("pedidos.xlsx", headers=["id", "status"])
book.append({"id": 123, "status": "novo"})
book.update_where("id", 123, {"status": "concluído"})
book.save()
```

`Spreadsheet.open(..., data_only=True)` serve para leitura de valores calculados; o SDK bloqueia `save()` nesse modo para não descartar fórmulas. Em atualizações, use a abertura padrão. A API `native` permite acessar recursos avançados do openpyxl.

Para envio, `send_mail(...)` requer host, porta, remetente, destinatário, texto e credenciais SMTP; `read_mail(...)` lê via IMAP sem marcar mensagens como lidas. Passe segredos via `ctx.credential(...)`, nunca no código ou nos logs. O extra `email` não provisiona caixa postal nem substitui a configuração do provedor.

`DesktopApp` automatiza controles acessíveis de aplicativos Windows, não uma sessão sem interface gráfica. Para capturar evidências de falhas, use o ciclo `with`; por padrão, o SDK anexa uma imagem da janela ao finalizar com exceção:

```python
from nexus_sdk.desktop import DesktopApp

with DesktopApp.connect(title="Meu ERP") as app:
  janela = app.window(title="Meu ERP")
  DesktopApp.click(app.control(janela, title="Processar"))
```

A captura automática pode ser desativada ou ampliada para a tela inteira:

```python
with DesktopApp.connect(title="Meu ERP", capture_failure_screenshot=False) as app:
  ...

with DesktopApp.connect(title="Meu ERP", capture_mode="screen") as app:
  ...
```

`window` é o padrão e captura somente a janela selecionada; `screen` captura a área de trabalho inteira. As imagens são enviadas como artefatos da execução, não como linhas de log. A captura depende de uma sessão Windows interativa e da variável interna `NEXUS_ARTIFACTS_DIR` fornecida pelo Agent.

`SapGui.connect()` usa uma sessão **já aberta** no SAP GUI for Windows; não se aplica ao SAP Fiori/web e depende de SAP GUI Scripting permitido no cliente e no servidor. Em ambos os casos, valide a execução na mesma sessão Windows usada pelo Agent antes de colocar o robô em produção.

## Criando um bot

```bash
nexus init meu-bot
cd meu-bot
nexus venv
```

O comando cria a estrutura inicial:

```text
meu-bot/
├── bot.py
├── inputs.json
├── fixtures.json
├── nexus.toml
└── requirements.txt
```

O `requirements.txt` gerado fixa o SDK por tag pública do GitHub. Isso garante que o Agent instale a mesma versão do SDK quando executar o pacote em produção.

## Automações transacionais

Escolha o modelo pelo tipo de tarefa.

| Comando | Uso |
| --- | --- |
| `nexus init simples` | Execução com entrada e saída tipadas. Também aceita `--template simple`. |
| `nexus init pedidos --template transactional` | Uma mensagem da fila `entrada` por execução. |
| `nexus init consulta --template web` | Chromium com Playwright. Instale o extra `web` e rode `python -m playwright install chromium`. |
| `nexus init erp --template sap` | Consulta uma sessão aberta no SAP GUI para Windows com Scripting habilitado. |

Para testar a fila com a mensagem fictícia do projeto gerado, use os comandos abaixo no ambiente com o SDK instalado.

```bash
cd pedidos
python -m unittest discover -s tests
nexus validate --strict
nexus run --fixtures fixtures.json
```

O resultado esperado é `{"processed": 1, "id": "m1"}`. Em produção, vincule a fila `entrada` no Nexus. Para adaptar o bot, substitua o conteúdo de `bot.py` e adicione um campo `pedido` ao `payload` da mensagem de teste.

```python
from nexus_sdk import BusinessError, TransactionalAutomation, robot


@robot
class Pedidos(TransactionalAutomation):
    def process_transaction(self, ctx, transaction):
        pedido = transaction.payload.get("pedido")
        if not pedido:
            raise BusinessError("Pedido ausente")
        return {"pedido": pedido}

    def on_success(self, ctx, transaction, result):
        ctx.log.info("Pedido processado")

    def on_business_error(self, ctx, transaction, error):
        ctx.log.warning("Pedido rejeitado")

    def on_system_error(self, ctx, transaction, error):
        ctx.log.error("Falha técnica no processamento")
```

- Após `setup`, o método `get_transaction(ctx)` chama `ctx.queues.consume()` uma vez. Se retornar `None`, o bot finaliza com `{}` e pula o processamento, o contrato de saída e os hooks da transação.
- `on_success` recebe o resultado validado antes de `teardown` e da gravação. A confirmação da mensagem e o reprocessamento cabem ao orquestrador.
- Falhas na obtenção, no processamento, na validação da saída ou em `on_success` chamam `on_business_error` para `BusinessError` e subclasses, incluindo `ValidationError`. As demais exceções chamam `on_system_error`. Se a obtenção falhar, `transaction` será `None`. O framework propaga a exceção original mesmo se o hook falhar.
- `setup` e `teardown` pertencem ao ciclo da automação e ficam fora dos hooks da transação. Os métodos do framework são síncronos.

## Recursos, relatórios e evidências

Use `ctx.use(recurso)` com gerenciadores de contexto Python, por exemplo `self.browser = ctx.use(Browser())` em `setup`. O SDK libera os recursos em ordem inversa após `teardown`, inclusive em falhas. O `Browser` tenta capturar até três páginas ao receber uma exceção. Use `Browser(capture_failure_screenshot=False)` se as telas contiverem dados sensíveis.

Cada processo iniciado por `nexus run` recebe uma pasta `artifacts/run-*/`. O terminal informa o caminho em stderr. O resultado JSON continua em stdout.

- `files/` recebe as capturas e os arquivos criados com `ctx.artifact_path("nome.txt")`.
- `report.json` registra estado, duração, até 2.000 eventos e, em caso de erro tratado pelo runtime, código, tipo e localização da falha. `events_truncated` indica se o limite foi atingido.
- No agente, cada etapa emite linhas JSON no fluxo de logs com `execution_id`, `name`, `status` e `duration_ms`. Os estados possíveis são `started`, `completed` e `failed`.

O SDK mascara os valores textuais das credenciais conhecidas em logs do framework e no traceback de `--debug`. Evite dados sensíveis em nomes de etapas, `print`, entradas, resultados e arquivos. A máscara não protege capturas de tela nem valores transformados. Revise os arquivos antes de compartilhá-los.

`nexus package` e `nexus publish` excluem `fixtures.json` e `artifacts/`. Em projetos existentes, adicione ambos ao `.gitignore`. Para fixtures com nomes personalizados, use o sufixo `.local.json` ou mantenha os arquivos fora do projeto.

## Ambiente virtual

Crie o ambiente do projeto:

```bash
nexus venv
```

Por padrão, ele instala apenas o próprio SDK. Para instalar também as dependências do bot:

```bash
nexus venv --install-requirements
```

Para abrir uma sessão já com o ambiente ativado:

```bash
nexus venv --shell
```

Ou ative manualmente:

macOS/Linux:

```bash
source .venv/bin/activate
```

Windows:

```powershell
.\.venv\Scripts\Activate.ps1
```

## Exemplo de bot

```python
from dataclasses import dataclass

from nexus_sdk import Automation, Context, Model, robot


@dataclass
class Entrada(Model):
    nome: str


@robot
class MeuBot(Automation):
    input_model = Entrada

    def run(self, ctx: Context):
        data = ctx.params
        ctx.log.info(f"Olá, {data.nome}")
        return {"mensagem": f"Processado para {data.nome}"}
```

Execute localmente:

```bash
nexus run --inputs inputs.json
```

### Credenciais e filas locais (`--fixtures`)

`nexus run` nunca contata a API nem o vault de credenciais do painel. Para testar um bot que usa `ctx.credential(...)` ou `ctx.queues`, crie um fixture com valores fictícios (não versionar). `nexus init` já gera um vazio:

```json
{
  "inputs": { "name": "Minha empresa" },
  "environment": {},
  "credentials": {},
  "queues": {}
}
```

Preencha só o que o bot usa. Exemplo completo, com fila de entrada (`input` com `message` aninhada) e de saída (`output`):

```json
{
  "inputs": { "nome": "Acme" },
  "environment": { "URL_BASE": "https://exemplo.com" },
  "credentials": { "erp": { "username": "teste", "password": "teste" } },
  "queues": {
    "input": {
      "id": "fila-1",
      "name": "entradas",
      "message": { "id": "msg-1", "payload": { "pedido_id": 123 }, "attempts": 1 }
    },
    "output": { "id": "fila-2", "name": "resultados" }
  }
}
```

```bash
nexus run --fixtures fixtures.json --publications-output publicacoes.json
```

Os nomes em `credentials` precisam bater com os usados em `ctx.credential(...)` e listados em `credentials = [...]` no `nexus.toml`. Sem `message`, `ctx.queues.consume()` sempre retorna `None`; sem `output`, `ctx.queues.publish(...)` lança `ConfigurationError`. `publish()` nunca escreve de volta no `fixtures.json` (só leitura/entrada) — `--publications-output` grava o que seria publicado em um arquivo JSON separado e descartável, sem enviar nada de verdade. As chaves de `environment` viram variáveis de ambiente reais (leia com `os.environ.get("CHAVE")`); um `.env` na raiz do projeto também é carregado automaticamente, com `environment` do fixture tendo prioridade em caso de chave repetida.

## Validação

```bash
nexus validate
nexus validate --strict
```

O modo `--strict` é indicado antes de empacotar para produção.

## Empacotamento

```bash
nexus package --version 1.0.0
```

O pacote será gerado em:

```text
dist/meu-bot-1.0.0.zip
```

A versão também é atualizada no `nexus.toml`.

## Arquivo `nexus.toml`

Exemplo:

```toml
name = "meu-bot"
entrypoint = "bot.py"
version = "1.0.0"
credentials = []

[runtime]
python = "3.12"
sdk_min = "0.4.0"
```

### Política de dependências

Opcionalmente, declare os nomes de pacotes revisados em `[dependency_policy].approved`. `nexus validate` inclui um aviso para cada dependência fora da lista, normalizando maiúsculas e separadores (`-`, `_` e `.`). O aviso também aparece em `stderr` ao empacotar; `nexus package` não bloqueia a geração do pacote. A opção `nexus validate --strict` retorna código diferente de zero quando houver qualquer aviso.

```toml
[dependency_policy]
approved = ["nexus-sdk", "requests", "playwright"]
```

Mantenha a lista alinhada à política de revisão da sua equipe. A validação é um alerta local, não uma análise de segurança nem uma garantia de que os pacotes listados são confiáveis.

## Comandos disponíveis

Desenvolvimento local (sem conta):

```bash
nexus init meu-bot                              # cria a estrutura inicial do projeto
nexus venv                                       # cria o ambiente virtual (--install-requirements para libs extras)
nexus validate --strict                          # valida nexus.toml e o entrypoint antes de publicar
nexus doctor                                     # diagnostica ambiente local, projeto e autenticação
nexus inspect                                    # mostra os dados do projeto para cadastrar uma versão
nexus bump --part minor                          # incrementa a versão em nexus.toml (major/minor/patch)
nexus run --inputs inputs.json                   # executa o bot localmente
nexus package --version 1.0.0                    # gera dist/meu-bot-1.0.0.zip
```

Autenticado (Personal Access Token), com paridade total ao painel web:

Cada `nexus login` salva um **perfil** separado (URL da API + token), nomeado a partir da URL (ou `--profile <nome>` para escolher o nome). Isso cobre tanto múltiplos ambientes (local/staging/produção) quanto múltiplas contas dentro do mesmo ambiente — basta nomear os perfis explicitamente:

```bash
nexus login --api-url http://localhost:8000 --profile local

nexus login --api-url https://api-staging.suaempresa.com --profile staging-clienteA
nexus login --api-url https://api-staging.suaempresa.com --profile staging-clienteB

nexus login --api-url https://api.suaempresa.com --profile prod-clienteA
nexus login --api-url https://api.suaempresa.com --profile prod-clienteB

nexus profile-list                                          # lista os perfis salvos e qual está ativo
nexus profile-use prod-clienteB                              # troca o perfil ativo sem pedir login de novo
```

Sem `--profile`, o nome é derivado da URL da API — então dois logins na mesma URL sem `--profile` explícito se sobrescrevem; use nomes explícitos quando tiver mais de uma conta na mesma URL.

Também dá para sobrepor o perfil ativo só na sessão atual do terminal, sem mexer no padrão salvo:

```bash
NEXUS_PROFILE=local nexus publish --version 1.0.1 --publish
```

```bash
nexus login --api-url https://api.suaempresa.com          # autentica o CLI e salva o token localmente
nexus whoami                                                # mostra a conta e organização autenticadas
nexus logout                                                # remove as credenciais salvas (use --profile para remover só um perfil)
nexus environment-use STAGING                               # define o ambiente padrão (valida acesso antes de salvar)
nexus publish --version 1.0.1 --publish                     # empacota, envia e publica uma nova versão
nexus publish --version 1.0.1 --environment DEVELOPMENT      # publica e já define como atual no ambiente (implica --publish)
nexus automation-create --name "Meu Bot"                    # cria a automação sem publicar nenhuma versão
nexus automation-list --environment DEVELOPMENT              # lista as automações do ambiente
nexus automation-get --automation-id <id>                    # ver detalhes de uma automação
nexus automation-update --automation-id <id> --name "Novo nome"  # atualiza a automação (substitui todos os campos)
nexus automation-archive --automation-id <id>                # arquiva a automação
nexus automation-restore --automation-id <id>                # restaura uma automação arquivada
nexus automation-delete --automation-id <id>                 # remove a automação
nexus pull --automation-id <id> --version 1.0.1 --output ./meu-bot   # baixa e extrai uma versão publicada
nexus set-current --version 1.0.1 --environment DEVELOPMENT  # define a versão ativa de um ambiente
nexus promote --from DEVELOPMENT --to STAGING --version 1.0.1  # promove uma versão para o próximo ambiente
nexus deployment-list                                         # mostra a versão implantada em cada ambiente
nexus deployment-history                                      # histórico de promoções/implantações
nexus deployment-rollback --event-id <id>                     # reverte uma promoção usando o histórico
nexus environment-list                                        # lista os ambientes disponíveis para o seu perfil
nexus credential-create --name "API Key" --data CHAVE=valor  # cria uma credencial no ambiente selecionado
nexus credential-update --credential-id <id> --name "API Key" --data CHAVE=novo_valor  # atualiza uma credencial
nexus credential-delete --credential-id <id>                 # remove uma credencial
nexus credential-list --environment DEVELOPMENT              # lista credenciais do ambiente
nexus credential-bind --credential-id <id> --credential-id <id2>  # associa credenciais à automação do projeto
nexus environment-set --set CHAVE=valor --set OUTRA=valor2   # define variáveis de ambiente (ENV) da automação (merge por padrão; --replace substitui todas)
nexus environment-get                                        # mostra as variáveis de ambiente (ENV) da automação
nexus trigger-create --name "Diário" --type SCHEDULE --cron "0 9 * * *"  # cria um disparador de agendamento
nexus trigger-list                                           # lista disparadores da automação do projeto
nexus trigger-update --trigger-id <id> --name "Diário" --type SCHEDULE --cron "0 10 * * *"  # atualiza um disparador
nexus trigger-toggle --trigger-id <id>                       # ativa/pausa um disparador
nexus trigger-delete --trigger-id <id>                       # remove um disparador
nexus queue-create --name "fila-entrada"                     # cria uma fila no ambiente selecionado
nexus queue-get --queue-id <id>                              # ver detalhes de uma fila
nexus queue-update --queue-id <id> --name "fila-entrada-v2"  # atualiza nome/descrição de uma fila
nexus queue-messages --queue-id <id> --status FAILED         # lista mensagens de uma fila
nexus queue-delete --queue-id <id>                           # remove uma fila (sem vínculos/histórico)
nexus queue-bind --input-queue-id <id> --output-queue-id <id2>  # associa filas de entrada/saída à automação
nexus queue-send --queue-id <id> --data pedido=123           # publica uma mensagem em uma fila
nexus webhook-create --name "Notificar" --url https://exemplo.com/hook --trigger-on SUCCEEDED  # ação de saída
nexus webhook-list                                           # lista as ações de saída (webhooks) da automação
nexus webhook-update --webhook-id <id> --name "Notificar" --url https://exemplo.com/hook2  # atualiza um webhook
nexus webhook-delete --webhook-id <id>                       # remove um webhook
nexus execution-create --request-key "chave-1" --input cidade=SP  # dispara uma nova execução
nexus execution-list --limit 20 --status FAILED               # lista execuções do ambiente
nexus execution-logs --execution-id <id> --limit 100          # mostra os logs de uma execução
nexus execution-cancel --execution-id <id>                    # cancela uma execução em fila ou em andamento
nexus execution-retry --execution-id <id>                     # repete uma execução criando uma nova a partir dela
```

Por padrão a saída é impressa de forma legível (tabela para listas, incluindo respostas paginadas com `items`/`total`; `chave: valor` para objetos); use `--json` antes do subcomando (ex: `nexus --json trigger-list`) para obter a resposta bruta da API em JSON, útil em scripts/CI.

Use `nexus environment-use STAGING` para definir o ambiente padrão usado quando `--environment` não é informado nos demais comandos; o comando valida se seu token tem acesso ao ambiente (consultando `/environments`) antes de salvar a preferência localmente.

`nexus pull` aceita `--automation-id` diretamente (sem precisar de um `nexus.toml` local), útil quando você ainda não tem o projeto na máquina; use `--zip-only` para salvar apenas o `.zip` sem extrair, e `--force` para sobrescrever arquivos existentes ao extrair.

Veja exemplos completos de cada comando em [docs/sdk.md](../../docs/sdk.md).

## Publicação no GitHub

O SDK é distribuído pelo repositório público:

```text
https://github.com/NexusOrchestrator/nexus_sdk
```

Para publicar uma nova versão:

```bash
cd apps/sdk
git status
git add .
git commit -m "Release SDK 0.4.9"
git tag v0.4.9
git push origin main
git push origin v0.4.9
```

Atualize a versão em:

```text
apps/sdk/pyproject.toml
apps/sdk/src/nexus_sdk/__init__.py
apps/sdk/src/nexus_sdk/cli.py
```

## Testes

A partir da raiz do monorepo:

```bash
PYTHONPATH=$PWD/apps/sdk/src python -m unittest discover apps/sdk/tests
```

## Documentação relacionada

- [Guia completo do SDK](../../docs/sdk.md)
- [Deploy Railway](../../docs/deploy-railway.md)
