# Sussurro no Omarchy (Hyprland)

Dois arquivos para copiar e uma aba nova no app.

## Regras de janela: `sussurro.lua`

```sh
cp contrib/omarchy/sussurro.lua ~/.config/hypr/sussurro.lua
```

E em `~/.config/hypr/hyprland.lua`, depois do `require("default.hypr.omarchy")`:

```lua
require("hypr.sussurro")
```

O que as regras fazem:

- Janela principal (`Sussurro`): opaca e renderizada mesmo sem foco, para o CUDA/Tk nao travarem em outro workspace.
- Barra de gravacao (`SussurroBar`, 103x30): flutuante, fixa em todos os workspaces, sem tomar foco ao abrir (`no_initial_focus`) ou passar o mouse (`no_follow_mouse`), sem sombra/animacao e com `rounding = 15`. Um clique pode focar a barra e aciona X, confirmar ou arrastar. Nao use `no_focus`: no Hyprland essa regra exclui a janela do hit-test do ponteiro e os cliques passam para o app de baixo. O Tk em X11 nao tem transparencia por pixel, entao e o Hyprland que recorta os cantos da capsula.

- Indicador de reunião (`SussurroMeeting`, 112x26): mesmas regras da barra, com `rounding = 13`. Fica onde foi solto; pausar e esconder pelo próprio indicador.
- `sussurro-sem-titulo`: tira a barra de título (`hyprbars:no_bar`) que o Omarchy 4.5 põe em toda janela de workspace flutuante. Ela cobria os botões da cápsula. O campo só existe com o plugin carregado, então a regra é tentada com `pcall` e de novo quando a barra ou o indicador abrem.

Valide com `hyprctl reload && hyprctl configerrors`.

A barra pergunta ao Hyprland (socket `.socket.sock`) onde o cursor esta e qual a area util do monitor, porque o Tk em XWayland enxerga uma tela unica com todos os monitores e o ponteiro dele congela fora de janelas X. Coordenadas coincidem com as do X com `xwayland:force_zero_scaling` (padrao do Omarchy) e monitores em escala 1.

## Atalho do ditado: trocado pelo app

No Wayland o app não ouve o mouse global: o ditado é um bind do Hyprland que roda `sussurro toggle`. Em **Configurações**, os botões **Alterar** do *Atalho do mouse* e do *Atalho do teclado* capturam o botão (meio ou laterais) ou a combinação (com Super, Ctrl ou Alt, ou uma tecla F) e reescrevem só o bloco `-- >>> Sussurro` de `~/.config/hypr/bindings.lua`. *Ação do atalho* em **segurar** troca o bind por `o.bind_hold` (`start` no aperto, `stop` na soltura).

Antes de gravar, o app confere o Lua (`luac -p`) e se a combinação já é de outro bind. Depois roda `hyprctl reload`; se aparecer erro novo em `hyprctl configerrors`, volta o arquivo anterior (cópia em `bindings.lua.bak.sussurro`). Linhas soltas antigas com `"Sussurro toggle"` viram o bloco na primeira troca.

## Atalho para cancelar o ditado

`sussurro cancel` descarta o ditado sem precisar clicar no X da barra. Também vale enquanto o ditado termina de processar. Sem ditado, responde `ok` e não altera nada. Não cancela reuniões ou transcrições de arquivo e não apaga texto já colado no modo simultâneo. `toggle` confirma a gravação, não cancela.

Bind sugerido: **Super+Shift+Escape**. No Hyprland com configuração Lua, adicione ao seu arquivo de binds:

```lua
o.bind("SUPER + SHIFT + ESCAPE", "Cancelar ditado", "sussurro cancel")
```

Se você usa a configuração `.conf`, o equivalente é:

```ini
bind = SUPER SHIFT, Escape, exec, sussurro cancel
```

O app precisa estar aberto. Se não instalou o comando `sussurro`, use o caminho absoluto do Python do venv e do `app.py`, seguido de `cancel`. O cliente do atalho não carrega Tk, áudio ou CUDA.

## Gestos do headset: `70-mchose-x9.rules`

A aba **OMARCHY** do app aciona o ditado pelo headset MCHOSE X9 sem tocar no PC. O fone so entrega ao PC volume +/-, play/pause e o audio; o mute do mic nao gera evento (so zera o audio e toca um aviso). Por isso os gestos sao:

| Gesto | Como e detectado |
|---|---|
| Roda de volume invertida rapido (vol+ e vol- em < 0,5 s) | evdev do *Consumer Control* do fone |
| Toque duplo no mute (mic zerado por ate 7 s) | silencio digital no fluxo do mic, ignorando o aviso de voz (~1,5 s) |

O gesto de mute fica desligado por padrao: silencio digital tambem pode ocorrer sem apertar o botao e causar ativacoes involuntarias. A roda usa eventos de botao do dispositivo e continua disponivel. Interrupcoes do fluxo de audio descartam a deteccao de mute pendente.

Girar a roda em uma direcao so continua sendo volume. Com "Enter automatico" ligado, ao terminar de colar o Sussurro aperta Enter. O mic padrao do sistema segue o fone (X9 com som -> X9; mudo/desligado por 10 s -> mic reserva); para o Sussurro seguir o padrao, escolha o microfone `pipewire` no card de configuracao.

Ler os botoes do fone sem root exige a regra udev. O botao **Instalar regra udev** da aba faz isso via `pkexec`; a mao:

```sh
sudo install -Dm644 contrib/omarchy/70-mchose-x9.rules /etc/udev/rules.d/70-mchose-x9.rules
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=input --action=change
```

Outros headsets entram como perfis em `sussurro_devices.py` (`PROFILES`): nome do dispositivo evdev e trecho do nome da fonte de audio.
