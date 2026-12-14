# WTC LG (Windows Tray Controller LG) - Controle seu AC do Windows

Aplicativo moderno para a bandeja do sistema (System Tray) do Windows 11/10 para controle em tempo real do ar-condicionado **LG Dual Inverter Voice** via nuvem **LG ThinQ API**.

Desenvolvido em **Python 3.11+** com **PySide6 (Qt)**, inspirado nas diretrizes visuais do macOS e flyouts modernos do Windows 11 (Dark Glass, Glassmorphism e micro-animações a 60 FPS).

<div align="center">
  <table>
    <tr>
      <td align="center"><img src="assets/app_mockup_off.png" width="260" alt="App Desligado (Standby)" /></td>
      <td align="center"><img src="assets/app_mockup_on.png" width="260" alt="App Ligado - Modo Refrigeração (Dark Glass)" /></td>
    </tr>
    <tr>
      <td align="center"><img src="assets/app_mockup_light_heat.png" width="260" alt="App Ligado - Modo Aquecimento (Tema Claro)" /></td>
      <td align="center"><img src="assets/app_mockup_black_fan.png" width="260" alt="App Ligado - Modo Ventilação (True Black)" /></td>
    </tr>
  </table>
</div>

---

## Recursos e Destaques

- **Flyout Inteligente na Bandeja:** Posicionamento automático próximo ao relógio/área de notificação com auto-ocultação ao perder foco.
- **Sincronização Bidirecional em Tempo Real:** Consulta assíncrona do status real do aparelho na nuvem LG ThinQ sem travar a interface gráfica.
- **Temas Dinâmicos e Adaptação ao Windows:** Suporte completo aos modos **Escuro (Dark Glass)**, **Preto Puro (Black OLED)** e **Claro (Light)** com detecção e sincronização automática com o tema do Windows 11.
- **Hero Split Animado:** Cortina de vento volumétrica e suave (Option A) que se expande, ondula e curva suavemente em direção a $+X$, acompanhando o estado de energia do aparelho.
- **Cores Dinâmicas por Modo de Operação:**
  - **Cool:** Cortina azul ciano suave
  - **Heat:** Cortina em tom quente suave
  - **Fan:** Cortina cinza neutro
  - **Dry:** Cortina verde menta suave
- **Controle de Temperatura de Alta Precisão:**
  - Steppers vetoriais centralizados `(+)` e `(−)` com limites seguros (18°C a 30°C).
  - Slider customizado com trilha contínua em gradiente e efeito de arrasto fluido com debounce inteligente (250ms).
- **Cards Interativos:**
  - **Mode:** Seleção rápida entre Cool, Heat, Fan e Dry.
  - **Fan Speed:** Rotação horária suave do ícone ao passar o mouse ou quando selecionado.
  - **Sleep:** Temporizadores rápidos (1h, 2h, 4h, 8h ou Off).
  - **Airflow:** Controle de oscilação contínua (*Swing*) e aleta fixa (*Vertical*) com animação fluida.
- **Modo Eco:** Interruptor animado para desligar ou ligar a luz do visor do ar-condicionado.
- **Comandos Rápidos:** Uma única conexão HTTPS reaproveitada, comandos que não esperam a sincronização e cliques repetidos agrupados (só o último valor é enviado).
- **Conexão Animada:** Ao testar o token, o botão vira um spinner, desliza ao centro e abre em verde com check (ou vermelho com X) antes de mostrar o resultado.
- **Exclusão de Dados em Etapas:** "Excluir Credenciais e Dados..." abre uma única janela (sem pop-ups nem som do Windows) que confirma, mostra cada etapa da exclusão e lista o que foi removido.
- **Inicialização Automática com o Windows:** Opção com caixa de seleção integrada diretamente no menu da bandeja ("Iniciar com o Windows"), iniciando de forma silenciosa e minimizada em segundo plano no boot do sistema via Registro do Windows (HKCU, sem exigir permissão de Administrador).

---

## Como Usar (Instalação Rápida)

Você **não** precisa instalar Python, clonar repositório ou configurar arquivos de texto complexos.

### Passo a Passo:

1. **Baixe o Aplicativo:**
   - Acesse a aba **[Releases](../../releases)** do repositório no GitHub.
   - Baixe o instalador **`WTC-LG-Setup-<versão>.exe`** (recomendado) ou o ZIP portátil **`WTC-LG-Portable-<versão>.zip`**.
   - Rode o instalador (não pede Administrador) ou extraia o ZIP em qualquer pasta.
   - Atualizando? Feche o WTC LG pela bandeja antes; o instalador substitui a versão anterior.

2. **Obtenha seu Token PAT (LG ThinQ Connect):**
   - Acesse o portal oficial da LG: 👉 **[connect-pat.lgthinq.com/login](https://connect-pat.lgthinq.com/login)**
   - Faça login com a **mesma conta LG ThinQ** na qual o seu ar-condicionado está vinculado.
   - Crie um novo **Personal Access Token (PAT)** ou copie o token já existente.

3. **Inicie e Cole no App:**
   - Abra o **WTC LG** pelo Menu Iniciar (ou o **`WTC LG.exe`** da versão portátil).
   - O aplicativo se abrirá solicitando o token (ou clique no ícone da bandeja junto ao relógio do Windows).
   - Cole o token no campo **Personal Access Token (PAT)** e clique em **Testar Conexão e Salvar**.
   - O assistente validará a conexão em tempo real, descobrirá o seu ar-condicionado; clique em **Salvar e Abrir Painel** e pronto!

> [!NOTE]
> Suas credenciais são salvas com segurança de nível bancário no cofre local da **Windows DPAPI** (`%APPDATA%\WTC LG`), criptografadas com a chave do seu próprio usuário do Windows.
>
> Você também pode ativar a opção **"Iniciar com o Windows"** com 1 clique direto no menu de contexto da bandeja (botão direito no ícone).
>
> Para remover tudo deste computador, use **"Excluir Credenciais e Dados..."** no menu. O token continua válido no portal da LG até você revogá-lo lá.

---

## Para Desenvolvedores (Execução via Código Fonte)

Caso deseje contribuir ou rodar a partir do código fonte em Python:

1. **Ambiente e Dependências:**
   ```bash
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. **Executar em modo desenvolvimento:**
   ```bash
   python ui_panel.py
   ```

3. **Gerar o instalador e o ZIP portátil:**
   Requer PyInstaller no venv (`venv\Scripts\python.exe -m pip install pyinstaller`) e o [Inno Setup 6 ou 7](https://jrsoftware.org/isdl.php).
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\build.ps1
   ```
   A versão vem de `__version__` em `ui_panel.py`. Os arquivos saem em `release\`: `WTC-LG-Setup-<versão>.exe`, `WTC-LG-Portable-<versão>.zip` e `SHA256SUMS.txt`.

---

## Estrutura do Projeto

```text
├── assets/                 # Ícones vetoriais SVG, assets gráficos e frames
├── scripts/build.ps1       # Gera instalador (Inno Setup) e ZIP portátil em release/
├── ui_panel.py             # Aplicativo principal (painel, bandeja, menus)
├── thinq_client.py         # Cliente LG ThinQ: conexão única, fila de comandos, teste de token
├── credentials_dialog.py   # Tela "Conectar LG ThinQ"
├── loading_success.py      # Botão animado do teste de conexão (molas)
├── clear_data_dialog.py    # Exclusão de dados em etapas
├── credentials_backend.py  # Cofre DPAPI, preferências e limpeza de dados
├── theme.py / common.py    # Paletas dos temas e utilitários compartilhados
├── ac_unit.py              # Desenho vetorial do ar-condicionado
├── WTC LG.spec             # Configuração do PyInstaller
├── installer.iss           # Configuração do Inno Setup
├── test_connection.py      # Diagnóstico e descoberta de dispositivos LG
├── test_control.py         # Teste interativo via terminal
├── .env.example            # Template de variáveis de ambiente (modo dev)
└── requirements.txt        # Dependências do projeto
```

---

## Licença

Projeto desenvolvido para fins de estudo e automação residencial pessoal.
