# PoE 2 Camera Control

Jogue **Path of Exile 2** no Windows usando apenas sua **webcam (ou celular via Camo Studio / DroidCam)** e **gestos das mãos** — emulando um controle Xbox 360 virtual com overlay transparente no estilo gótico do PoE 2, bússola direcional no centro da tela e modo automático de Combate / Inventário.

<p align="center">
  <img src="assets/demo_overlay.gif" alt="Demonstração do PoE 2 Camera Control" width="800" />
</p>

---

## Destaques

- **Sem linha de comando:** instalador de 1 clique (`Instalar.bat`) + atalho silencioso `PoE Control` + ícone na bandeja do Windows (com opção **Iniciar com o Windows**).
- **Overlay transparente estilo PoE 2 (always-on-top e click-through):** não bloqueia cliques do mouse, possui transparência configurável e pode ser arrastado livremente (`F5`) ou ocultado em 4 fases (`F6`).
- **Bússola central giratória:** anel gótico translúcido em volta do personagem com seta verde (movimento) e seta vermelha (mira/habilidades).
- **Baixa latência (60+ FPS):** rastreamento assíncrono com MediaPipe Tasks (`LIVE_STREAM`) + filtro *One Euro*.
- **Modo Combate ↔ Modo Inventário:** junte as mãos em **gesto de rezar** para abrir/fechar o inventário e navegar pelos slots com gestos.

---

## Instalação Fácil (Sem Linha de Comando)

> **Requisitos:** Windows 10/11 (64-bit) e uma webcam (ou celular conectado via USB com Camo Studio / DroidCam em 60 FPS).

1. Clique no botão verde **`Code` → `Download ZIP`** aqui no GitHub e extraia a pasta em qualquer lugar (ex.: `Documentos\PoE Control`).
2. Dê **duplo clique em `Instalar.bat`**.
   - Ele instala automaticamente tudo o que precisa (Python, bibliotecas, modelo de visão e o driver do controle virtual **ViGEmBus**).
   - Quando aparecer o instalador do **ViGEmBus**, clique em **Sim / Avançar** para concluir.
3. Ao final, dê **duplo clique no atalho `PoE Control`** (na pasta ou na Área de Trabalho).

---

## Como Configurar no Path of Exile 2

1. Abra o **PoE Control** *antes* de abrir o jogo (confirme o ícone verde na bandeja do Windows, perto do relógio).
2. No **Path of Exile 2**:
   - **Vídeo:** vá em `Options → Graphics → Mode` e selecione **`Windowed Fullscreen`** *(obrigatório para o overlay aparecer por cima do jogo)*.
   - **Controle:** na tela de Login / Seleção de Personagem, escolha **`Controller`** como método de entrada.
3. Apoie os cotovelos confortavelmente em frente à câmera e aperte **`F8`** para calibrar o centro neutro das mãos.

---

## Atalhos Globais (funcionam dentro do jogo)

| Tecla | Função |
| :--- | :--- |
| **`F5`** | Ativar / Travar **Modo Mover HUD** (arraste com o mouse e salva a posição automaticamente) |
| **`F6`** | Alternar fases da HUD: **`1 - Tudo`** → **`2 - Só Bússola`** → **`3 - Só Mãos + FPS`** → **`4 - Oculto`** |
| **`F7`** | Ressincronizar modo **Combate ↔ Inventário** (sem enviar botão ao jogo) |
| **`F8`** | **Calibrar** centro neutro das mãos |
| **`F9`** | **Pausar / Retomar** controle (esconde a HUD e zera o uso de CPU) |
| **`F10`** | **Fechar** o programa |

*(Todos os comandos também estão disponíveis clicando com o botão direito no ícone perto do relógio do Windows, junto com **Abrir Configuração** e **Iniciar com o Windows**.)*

---

## Controles Padrão (`config/poe2_profile.yaml`)

### Alternar Modo
- **Gesto de Rezar** (duas mãos juntas na vertical por ~0,35s) → Abre o inventário (`BACK`) e entra no **Modo Inventário**; repetir fecha (`B`) e volta ao **Modo Combate**.

### Modo Combate
- **Mão Esquerda (Movimento + Utilidade):**
  - Posição da palma → **Analógico Esquerdo** (andar em 360°)
  - `Punho` / puxar rápido p/ lados → **`B`** (Dodge Roll)
  - `Pinça` / subir rápido → **`DPAD_LEFT`** (Frasco de Vida)
  - `Paz (2 dedos)` / descer rápido → **`DPAD_RIGHT`** (Frasco de Mana)
  - `Joia` → **`A`** (Interagir / Loot)
  - `Hang Loose / Shaka 🤙` → **`DPAD_DOWN`** (Mapa)
- **Mão Direita (Mira + Habilidades):**
  - Posição da palma → **Analógico Direito** (mirar)
  - `OK (mergulhador 👌)` / golpe p/ baixo → **`X`** (Skill Principal)
  - `1 Dedo` / corte p/ esquerda → **`A`** (Skill 1)
  - `Paz (2 dedos)` / golpe p/ cima → **`Y`** (Skill 2)
  - `3 Dedos` / corte p/ direita → **`RT`** (Skill 3)
  - `Rock 🤘` → **`LT`** (Skill 4)
  - `Hang Loose / Shaka 🤙` → **`DPAD_DOWN`** (Mapa)

### Modo Inventário
- **Mão Esquerda (movimentos rápidos):** Cima / Baixo / Esquerda / Direita → **D-Pad** (navegar slots)
- **Mão Direita:**
  - Deslizar Esquerda / Direita → **`LB` / `RB`** (trocar abas)
  - `Pinça` → **`A`** (Pegar / Equipar)
  - `OK 👌` → **`X`** (Mover rápido / Usar)
  - `Paz (2 dedos)` → **`Y`** (Ação secundária)
  - `Joia 👍` → **`B`** (Voltar / Cancelar)

Todos os gestos, sensibilidade (`radius` / `deadzone`) e transparência (`alpha`) podem ser personalizados em [`config/poe2_profile.yaml`](config/poe2_profile.yaml).

---

## Aviso sobre Regras do Path of Exile 2 (ToS)

Este projeto respeita a regra de **"1 ação do jogador = 1 ação no servidor"** (cada gesto ou movimento aciona apenas 1 botão do controle, sem automação ou macros de múltiplas ações).

---

## Para Desenvolvedores (CLI)

```powershell
# Instalar dependências (pulando o prompt bloqueante do ViGEmBus durante o build)
$env:VGAMEPAD_SKIP_VIGEMBUS_INSTALL='true'
uv sync

# Executar com overlay transparente
uv run poe-control

# Modo debug com vídeo da webcam
uv run poe-control --camera-view

# Modo simulação (sem driver ViGEmBus)
uv run poe-control --dry-run
```

## Sobre o Autor

Criado por **Flavio Aparecido**:
- **X (Twitter):** https://x.com/sum1000o
- **GitHub:** https://github.com/FlavioAlmeidaa
- **LinkedIn:** https://www.linkedin.com/in/flavio-aparecido-a4a3b2208/

### Outros Projetos
- **PoE.cafe:** https://poe.cafe

## Licença

Distribuído sob a licença [MIT](LICENSE).
