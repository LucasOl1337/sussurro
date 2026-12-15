# Changelog

As mudanças de cada versão do Sussurro são registradas aqui. As versões seguem o formato `MAJOR.MINOR.PATCH`.

## [Não lançado]

- **Análise automática da reunião com IA:** quando a transcrição termina (gravação, áudio importado ou **Refazer com**), o texto vai para o Gemini 4 Neon pelo `agy`, na conta escolhida no `agyacc`, e a reunião ganha a aba **Análise** com resumo, decisões, tarefas com dono e prazo, pontos em aberto e próximos passos. Cada item traz o horário da fala, e clicar nele toca o áudio dali. Uma reunião de 5 min saiu em 25 s. A análise fica em `analise.md`, ao lado da transcrição; **Refazer análise** pede outra, **Cancelar análise** derruba o pedido e **Copiar** copia a aba aberta. Só o texto sai do PC: o `agy` roda sem ferramentas (`--sandbox`, `toolPermission: strict` só nessa chamada), recebe o pedido pela entrada padrão e a conversa que ele salva é apagada pelo id ao terminar. A caixa **Analisar com IA ao terminar** (`meeting_analysis`) desliga, e o texto de privacidade da aba passa a dizer o que sai da máquina. Modelo em `SUSSURRO_ANALYSIS_MODEL` (padrão `gemini-4-neon-high`).

## [0.12.0] — 2026-11-20

- **Barra de ditado no estilo do Wispr Flow:** cápsula preta de 103×30 com borda fina, botões redondos de 18 px (× à esquerda, ✓ à direita) e dez barras de 2 px que pulsam com o nível do áudio, cada uma com seu atraso no ciclo de 1 s. Transcrevendo, as barras apagam e um círculo girando ocupa o lugar do ✓; o × volta com o mouse em cima. Entra e sai com fade de 280 ms; erro deixa a borda vermelha e rola o motivo começando do início. A regra do Omarchy acompanha o tamanho (103×30, `rounding = 15`).
- **Janela no molde do Hub do Wispr Flow:** tema claro, barra lateral com ícones próprios no lugar da fileira de abas (Ditado, Ao vivo, Reunião, Estatísticas, Dicionário, Comparar, Omarchy e Configurações) e cartão principal com título e ações. O histórico vem agrupado por dia (Hoje, Ontem, data) numa moldura arredondada, hora à esquerda, tocar e copiar só no hover; ao lado, palavras, palavras por minuto, dias seguidos e tempo poupado. Configurações virou uma página de linhas (título, explicação, controle) no lugar da grade de combos, e EM USO AGORA com o gasto da nuvem foi para um cartão na barra lateral.
- Estatísticas, Dicionário (antes Biblioteca), Reunião e Comparar no tema claro; gráficos em verde-azulado. Figtree e EB Garamond (SIL OFL 1.1) em `assets/fonts/`, registradas pelo app ao abrir. Nenhum asset do Wispr Flow foi copiado.

## [0.11.0] — 2026-11-17

- **Indicador de reunião discreto:** a gravação de reunião ganhou uma pílula própria de 112×26, no estilo do Wispr Flow, com ponto vermelho piscando, tempo, **pausar/retomar** e **×** pra esconder. Antes ela ocupava a barra de ditado inteira (152×40), não tinha botão nenhum e perseguia o cursor de monitor em monitor. Agora fica onde você soltar, no monitor em que soltar (`meeting_pos` no `settings.json`), e começa embaixo, no meio da tela. Escondida, volta pelo botão **Mostrar indicador** da aba REUNIÃO ou sozinha na próxima reunião. A barra de ditado e o indicador aparecem juntos se você ditar durante a reunião.
- **Botões e arraste da barra funcionam no Omarchy 4.5:** em workspace flutuante o Omarchy põe barra de título (hyprbars) em toda janela, e na cápsula ela cobria o X e o ✓ e roubava o arraste. A regra `sussurro-sem-titulo` tira a barra de título da cápsula e do indicador, e só entra quando o plugin existe, sem quebrar a config de quem não usa. O arraste passou a mover a janela pelo Hyprland: o pedido de posição do Tk era ignorado e a barra voltava pro lugar.
- **Monitor em retrato:** com um monitor girado (transform 1/3), o Sussurro lia a largura e a altura do modo sem girar. A barra caía fora da tela ou no monitor errado, o cursor na metade de baixo não era achado e a colagem às vezes ia pra outra janela. Agora o tamanho do monitor no layout considera a rotação.
- **Arraste salva a posição de verdade:** a posição salva era a de antes do último movimento, e a barra voltava um pouco ao soltar.
- **Cursor no painel de configurações:** no XWayland do Omarchy 4.5 o ponteiro sumia sobre o painel, porque o cursor padrão do X é transparente. O app agora define o cursor explicitamente.

## [0.10.0] — 2026-10-23

- **Reunião com o modelo que você escolher:** o combo **MOTOR** da aba REUNIÃO lista os quatro modelos do seletor (Turbo, Large-v3, Grok e ElevenLabs), independente do ditado, e a reunião pronta ganha **Refazer com [modelo] [idioma]**. Antes o motor local era sempre o do ditado e o Transcrever de novo rodava o mesmo modelo com as mesmas opções, devolvendo o mesmo texto. Modelo local diferente do ditado carrega à parte, fora da trava do ditado, e solta a VRAM ao terminar; `reuniao.json` grava o `engine` usado.
- **Reunião longa não repete mais uma frase:** o whisper local da reunião não recebe mais os termos da Biblioteca como `hotwords`. Com os ~300 caracteres no prompt de cada janela, uma reunião de 39 min saía com 181 trechos e "O que acontece, tá?" 16 vezes a partir de 2:44; sem eles, 1.490 trechos com a fala toda. A Biblioteca continua corrigindo o texto depois, e a nuvem continua recebendo os termos.
- **Barra no tamanho certo em escala fracionária:** com `xwayland:force_zero_scaling` e monitor em 1,5, a cápsula era desenhada em 152×40 numa janela de 228×60 e sobrava uma moldura cinza. Agora ela acompanha o tamanho real da janela e os cliques no X e no ✓ caem no lugar certo.
- **Copiar no histórico:** arrastar o mouse sobre um ditado seleciona só um trecho, e Ctrl+C copia esse trecho. O clique simples continua copiando o ditado inteiro. Ao copiar, a linha fica verde por um instante com **✓ Copiado**, e a barra de status mostra quantos caracteres foram. A cópia agora usa o `wl-copy` numa thread, sem passar pelo clipboard do Tk: com a janela no XWayland dona da seleção, cada leitor `wl-paste --watch` do Omarchy era atendido no laço da interface, e às vezes o app travava ao copiar. O Copiar da reunião passa pelo mesmo caminho.
- **Fechar encerra de verdade:** Super+W ou o X da janela fecham o Sussurro de vez, como qualquer programa. Antes, no Linux, a janela só sumia e o app seguia rodando até um `sussurro quit`.
- **Lista de reuniões na aba REUNIÃO:** uma coluna à esquerda mostra todas as reuniões salvas (título, dia e duração), com a aberta em destaque; um clique troca de reunião e **+ Nova reunião** volta pra gravação. Antes só havia o combo ABRIR ANTERIOR na tela inicial e, com uma transcrição aberta, não dava pra ir pra outra. Durante gravação ou transcrição a lista fica só pra ver.
- **Reuniões antigas não somem mais:** sem a pasta Documentos configurada, o `xdg-user-dir` devolve o próprio `$HOME` e o app passava a ler `~/Reuniões` (vazia) em vez de `~/Documents/Reuniões`.

## [0.9.0] — 2026-10-20

- **Reunião na nuvem:** a aba REUNIÃO ganha o combo **MOTOR** (Local, Grok ou ElevenLabs), salvo em `meeting_engine`. Com Grok ou ElevenLabs, o provedor transcreve e separa as vozes (`diarize`), sem Nemotron nem GPU, pro notebook sem NVIDIA gravar reunião com quem falou o quê. Cada lado sobe uma vez em Opus 32k só com os trechos de fala, os dois em paralelo, e a transcrição não segura o ditado nem a troca de modelo. Arquivo importado com número fixo de falantes passa o número pra ElevenLabs (`num_speakers`). Reunião real de 9 min: 10 s no Grok, 14 s na ElevenLabs. O padrão continua Local.
- **Refazer não trava mais o MODELO:** depois de um Refazer, os combos MODELO e EXECUTAR EM ficavam cinzas até reabrir o app, então não dava pra voltar pro Turbo local ou trocar pro Grok. A marca de "refazendo" caía numa cópia da entrada que a lista desenha, e o fim do Refazer nunca destravava os combos.
- **Gasto da nuvem:** embaixo do EM USO AGORA aparece o gasto do mês do provedor escolhido. A ElevenLabs mostra créditos e dólares, lidos dos cabeçalhos `character-cost` e `fiat-cost-before-overages` de cada transcrição, e o Grok mostra minutos e pedidos, porque a xAI não devolve custo. A aba ESTATÍSTICAS ganha a mesma conta e o saldo da conta ElevenLabs (`/v1/user/subscription`), que só aparece se a chave tiver a permissão `user_read`. O livro fica em `cloud-usage.json`, ao lado do app, sem texto nem áudio. Só pedidos de verdade contam, inclusive Refazer e COMPARAR.

## [0.8.0] — 2026-10-16

- **Microfone sem lixo:** a lista mostra só **Padrão do PC** e os microfones conectados de verdade (`MCHOSE X9`, `FIFINE Microphone`), sem os plugins do ALSA (`lavrate`, `speex`, `upmix`, `vdownmix`...). Escolher um mic específico grava dele mesmo com o PipeWire segurando o aparelho.
- **Trocar o modelo é um clique:** escolher em MODELO ou EXECUTAR EM já carrega. Antes o combo mudava e o ditado continuava no modelo antigo até clicar em **Aplicar modelo**, que passava despercebido: desde 10/10 nenhum ditado tinha saído na nuvem.
- **EM USO AGORA** diz com certeza o que transcreve o próximo trecho (`Grok (xAI) · nuvem`, `Large-v3 · GPU NVIDIA`) e avisa em laranja quando a nuvem caiu e o Turbo local assumiu, ou quando o outro provedor respondeu. O status de cada trecho e o histórico (`engine`) registram o motor que de fato transcreveu.
- Saiu o combo **Canal do PC**: o áudio do PC é sempre a saída padrão do sistema.

- **Ditado na nuvem, opcional:** o seletor ganha **ElevenLabs Scribe** e **Grok (xAI)**. Não ocupam VRAM (o Large-v3 local prende 2,1 GB mesmo parado) e acertam mais termos técnicos: 29 e 28 de 31 nos ditados reais, contra 18 do Large-v3. Custam de 1,5 a 3 s por trecho. Credencial só por variável de ambiente, chaveiro (`secret-tool ... servico elevenlabs tipo api-key`) ou login do Grok CLI; nada vai pro `settings.json`.
- Se a nuvem falhar, o mesmo trecho sai no Turbo local, que carrega na hora; por 60 s o ditado fica no local e depois tenta a nuvem de novo. O Turbo emprestado sai da VRAM após 2 min ocioso (fica ~200 MB de contexto CUDA até reabrir o app). Reunião continua sempre local.
- O seletor fica só com **Turbo**, **Large-v3**, **ElevenLabs Scribe** e **Grok**. Automático, Tiny, Base, Small, Medium e Parakeet saíram; quem usava um deles passa pro Turbo. As dependências do Parakeet (`onnx-asr`, `onnx`, `onnxconverter-common`) saíram do `requirements-cuda.txt`; o cache em `~/.cache/sussurro/models/parakeet-*` pode ser apagado.
- COMPARAR traz os modelos de nuvem desmarcados, pra nenhuma frase sair do PC sem você marcar.
- **Refazer** no histórico dispara na hora com o modelo e o idioma atuais do Sussurro, sem abrir diálogo. Pra tentar outro motor, troca no seletor.
- A Biblioteca não quebra mais o Refazer quando o Whisper escreve termo hifenizado (`claude-code` → `Claude Code`). O erro `KeyError: 'claude code'` nas 11h04 vinha daí.
- Ditar com a janela do Sussurro em foco volta a só salvar no histórico, sem colar, sem erro e sem Enter automático. A v0.7.0 marcava esses ditados como falha.
- `sussurro transcribe` (áudio do WhatsApp pelo Hermes) não disputa mais o modelo com um ditado em andamento: responde ocupado em JSON e o Hermes pode tentar de novo.
- Botão **Liberar espaço** no histórico: apaga o WAV de ditados com texto mais antigos que N dias, depois de mostrar quantos arquivos e quantos MiB. O texto fica; áudio sem texto nunca é apagado. Entradas sem áudio mostram "Sem áudio".
- Depois de uma falha CUDA que descarta o modelo (VRAM cheia por um instante), o Sussurro recarrega o modelo salvo sozinho em 5 s, e o próximo atalho também dispara a recarga. Na v0.7.0 o ditado ficava parado até clicar em **Aplicar modelo**.
- A barra mostra **REUNIAO** com o tempo gravado enquanto uma reunião grava, mesmo fora da aba; pausada, fica cinza e o relógio para. O ditado tem prioridade e a barra volta pra reunião quando ele termina. O indicador não tem X nem confirmar.
- `sussurro meeting-start|meeting-stop|meeting-pause` espera o painel responder: `ok` quando aplicou, `err` com código de saída 1 quando não (gravação interrompida pendente, nada gravando, painel indisponível ou sem resposta a tempo).
- Reunião que falha ao iniciar não deixa mais uma "gravação interrompida" falsa bloqueando a próxima.

## [0.7.0] — 2026-10-02

### Adicionado

- `sussurro cancel` descarta o ditado atual, inclusive enquanto termina de processar, sem colar, arquivar ou apertar Enter. Bind sugerido Super+Shift+Esc em `contrib/omarchy/`.
- No Linux, fechar a janela esconde a interface e mantém motor e atalhos; `sussurro show` reabre e `sussurro quit` encerra. Abrir o app de novo reabre a instância viva.
- Sons opcionais de início, fim e erro, desligados por padrão.
- A barra mostra ocupado ou erro por um instante quando o pedido não pode ser atendido (modelo carregando, outro trabalho, falha).
- Botão **Refazer** em todos os ditados do histórico, com escolha de motor/modelo, dispositivo e idioma só para aquela tentativa. Reutiliza o WAV salvo, atualiza a mesma entrada e restaura o modelo habitual ao terminar. Se houver erro, mantém o texto anterior disponível para copiar.

### Corrigido

- X, ✓ e arrastar da barra no Hyprland: a regra `SussurroBar` troca `no_focus` (que tirava a janela do hit-test do ponteiro) por `no_follow_mouse`. Exige atualizar a regra local.
- A colagem vai para a janela onde o ditado começou, e o clique de foco não cai na barra quando o ponteiro está sobre ela.
- A entrega (colar, Enter, histórico) roda numa fila própria e não segura a transcrição do trecho seguinte.
- Trecho longo é cortado na última pausa completa detectada pelo VAD, não no meio da frase.
- Captura que para de mandar áudio gera erro visível e libera o mixer; loopback em silêncio não é confundido com captura morta.
- Ditado sem texto diz se o microfone não mandou sinal, se o áudio veio baixo demais (RMS < −50 dBFS) ou se a fala não foi reconhecida, e grava o nível do áudio na entrada. `sussurro transcribe` de arquivo sem fala devolve o mesmo diagnóstico sem criar entrada no histórico.
- Falha CUDA na inferência recarrega o modelo e repete o trecho uma vez antes de pedir nova aplicação.
- Segunda instância não toma o socket da viva; o servidor IPC sobrevive a clientes que travam ou fecham no meio.
- Ditado cancelado descarta segmentos pendentes e não entra no histórico.

## [0.6.0] — 2026-09-27

### Adicionado

- Aba REUNIÃO (Linux): grava o microfone e o áudio do PC em duas trilhas, transcreve cada lado na GPU com o modelo do ditado e separa várias vozes do mesmo lado com o Nemotron 3 Diarization. Eco dos outros no microfone fica de fora, falantes podem ser renomeados, a transcrição toca a partir de qualquer linha e sai em Markdown numa pasta por reunião. Importa qualquer arquivo de áudio e recupera a gravação se o app cair. Portado do Meeting Recorder de Jankees van Woezik (MIT).
- Comandos `meeting-start`, `meeting-stop` e `meeting-pause` para atalhos do Hyprland.
- Parakeet TDT 0.6B v3 (NVIDIA) no seletor de modelos e no COMPARAR: só GPU, convertido para FP16 no primeiro uso. O mais rápido de todos, mas sem idioma fixo; em português às vezes escorrega para o inglês.
- `sussurro_meeting.py` transcreve reuniões e arquivos pela linha de comando, no mesmo formato do bench do Meeting Recorder.

### Melhorado

- O ditado descarta o "Tchau." / "Obrigado." que o Whisper inventa no silêncio do fim: só sai o trecho que é inteiro uma frase-padrão e está bem abaixo do volume da sua fala.
- Sete abas cabem na largura da janela.

## [0.5.0] — 2026-09-19

- Integração com Hyprland Lua: foco usa `hl.dsp.focus`, e posicionamento da barra lê o resultado com `hyprctl repl`. Uma posição já aplicada volta a ser reconhecida, evitando comandos repetidos durante a gravação.
- No Hyprland, falhas de uinput ou clipboard interrompem a colagem/Enter com mensagem explícita, sem recorrer silenciosamente ao teclado virtual de `wtype`.
- Seleção do destino do ditado considera apenas o workspace visível no monitor e preserva a prioridade da janela focada (índice zero). Janelas de workspaces inativos não recebem mais o foco por sobreposição de coordenadas.
- Colagem confirma o foco antes de prosseguir, preserva Ctrl+Shift+V no fallback de terminais X11 e informa falha quando não há injeção Wayland disponível. Falhas de entrega impedem o Enter automático.
- Clipboard do Linux mantém o último ditado até outra cópia explícita: removida a restauração por temporizador que podia devolver uma imagem antiga antes de o terminal ler o texto. O log registra classe do destino e atalho enviado, sem conteúdo ditado.
- Colagem no Linux: o ditado foca a janela sob o mouse (e o campo, em Chromium/web) antes do Ctrl+V. No multi-monitor o teclado ficava numa tela e o ponteiro noutra, então o resultado às vezes não caía no campo selecionado.
- Aba COMPARAR: grave uma frase uma vez e veja o texto e os tempos de Tiny, Base, Small, Medium, Turbo e Large-v3.
- Execução individual ou paralela com até dois modelos; o mesmo áudio pode ser reutilizado sem nova gravação.
- Tempos separados de transcrição, carga/aquecimento, preparo/download e espera total. Cancelamento encerra os processos de teste; falhas ficam isoladas por modelo.
- Comparação em CPU ou NVIDIA, com idioma selecionável e importação de WAV de até 30 segundos. Sem colar texto, aplicar a Biblioteca ou alterar o histórico de ditados.
- O WAV temporário da comparação usa o cache privado do Sussurro, em vez do `/tmp` compartilhado, evitando falhas quando a cota temporária do sistema está cheia.

## [0.4.0] — 2026-09-15

### Adicionado

- Seletor de modelos multilíngues: Tiny, Base, Small, Medium, Turbo e Large-v3. Escolha CPU, GPU NVIDIA ou Automático e aplique sem reiniciar.
- Transcrição em CPU, sem exigir GPU dedicada. Instalação leve em `requirements.txt`; suporte NVIDIA em `requirements-cuda.txt`.
- Guia de modelos para PCs básicos, CPUs modernos e GPUs RTX 3060, 4070 e 4090.

### Melhorado

- Turbo passa a ser o padrão em GPU, com INT8/FP16 quando suportado; Base com INT8 é o padrão em CPU. Instalações antigas recebem esse padrão ao atualizar, preservando preferências e histórico.
- O seletor de execução agora mostra os nomes reais da GPU NVIDIA e da CPU. GPUs AMD também são detectadas e explicadas sem oferecer um alvo inválido: a instalação CUDA não mistura nem soma o backend ROCm/HIP.
- O seletor de microfone deixou de expor sozinho nomes opacos como `pipewire`, `pulse` e `default`: mostra o aparelho atual, distingue rota do sistema de acesso direto e explica em linguagem comum o que cada entrada faz, preservando o identificador técnico nas preferências.
- Troca de modelo bloqueada durante ditados/transcrições. Downloads ocorrem antes de liberar o modelo anterior; falhas tentam recuperá-lo pelo cache, sem carregar dois modelos simultaneamente.
- Cabeçalho e comando `status` mostram modelo, dispositivo, precisão e estado de carregamento reais.
- Modelos completos em cache carregam sem consultar a internet; downloads interrompidos são completados no próximo uso.
- Testes automáticos no GitHub em Python 3.11 e 3.14, usando as dependências de CPU.

### Também incluído desde o release v0.3.0

- Comando `transcribe <arquivo>` para transcrever e arquivar áudio local sem abrir o microfone ou colar texto; formatos como OGG/Opus, MP3 e M4A exigem FFmpeg no PATH.
- Posicionamento da barra corrigido em monitores com escala fracionária e origem deslocada.
- Vídeo de demonstração atualizado no site.

### Corrigido


- Gravações cuja transcrição falha agora preservam o WAV no histórico. A entrada exibe a falha e permite tentar novamente; quando funciona, o mesmo registro recebe o texto sem duplicar o áudio.
- Modo colar respeitado no Codex/ChatGPT: removida a exceção que forçava digitação caractere a caractere. Terminais continuam usando Ctrl+Shift+V.
- Interrupções do fluxo de áudio do fone descartam gestos de mute em andamento e pendentes, em vez de acionar o ditado. Detecção de mute por silêncio passa a ser opcional e desligada por padrão, pois o dispositivo também produz silêncio sem interação.
- Pedidos de ativação por IPC e pelo fone registram origem e motivo no log de desempenho, sem conteúdo do ditado.

## [0.3.1] — 2026-09-06

### Corrigido

- Colagem em terminais (foot, kitty, ghostty, …): o Sussurro envia Ctrl+Shift+V, o atalho nativo de colar, em vez de Ctrl+V. O Codex TUI trata Ctrl+V como colar imagem e mostrava `Failed to paste image` mesmo com texto no clipboard.
- App desktop do Codex (classe `ChatGPT`): a transcrição é digitada, porque Ctrl+V cola imagem e Ctrl+Shift+V nesta máquina dispara a voz em tempo real.

## [0.3.0] — 2026-09-05

Gestos do headset, barra que segue o monitor, site com vídeo e fontes com Xft no Linux.

### Adicionado

- Aba **OMARCHY** (Linux): gestos do headset MCHOSE X9 acionam o ditado sem tocar no PC — roda de volume invertida rápido ou toque duplo no mute (detectado pelo silêncio digital do mic). Liga/desliga, Enter automático, ajuste dos tempos, mic reserva, instalação da regra udev e feed de eventos, tudo na aba. Módulo `sussurro_devices.py`, pronto para outros perfis de fone.
- Comandos `toggle-enter`, `start-enter` e `stop-enter` por socket local: a sessão termina apertando Enter depois da última colagem, confirmando o envio da frase.
- `contrib/omarchy/`: regras de janela do Hyprland (`sussurro.lua`), regra udev do fone e passo a passo.

### Corrigido

- Barra de gravação no Hyprland: aparece no monitor onde o cursor está (antes ficava sempre no monitor do meio, porque o Tk em XWayland vê uma tela única e o ponteiro dele congela fora de janelas X). Agora pergunta ao socket do Hyprland. Módulo `sussurro_hypr.py`.
- Barra de gravação sem o retângulo escuro atrás da cápsula: no Hyprland ela vira uma janela gerenciada (classe `SussurroBar`) e a regra `rounding` recorta os cantos.
- Barra de gravação em X11 sem Hyprland: a janela é recortada na forma da cápsula pela extensão SHAPE (python-xlib, já instalado pelo pynput).
- Coluna da hora no histórico medida na fonte real; com Xft ela encostava no texto.
- Documentado que o Tk do Python do `uv` vem sem Xft (fontes bitmap); use o Python do sistema no Linux.

### Site

- Página em `docs/` (GitHub Pages) com vídeo de demonstração gravado numa bancada isolada, capturas de cada aba e comparação com o Wispr Flow.

## [0.2.0] — 2026-09-05

Suporte ao Linux e correções de latência na captura, no atalho e na colagem. O modelo permanece `large-v3`, CUDA, `float16`, com `beam_size=5`.

### Adicionado

- Porte para Linux: carregamento das bibliotecas CUDA, captura por ALSA/PulseAudio/PipeWire, monitor de áudio do PC, clipboard e adaptações da interface.
- Comandos `toggle`, `start`, `stop` e `status` por socket local, permitindo integrar o ditado aos atalhos do compositor Wayland. Disponíveis com `python app.py <comando>`.
- Injeção de texto em Wayland pelo `wtype`.
- Log local de desempenho com tempo de transcrição, entrega e parada até entrega, sem texto ditado ou áudio e com rotação de arquivos.
- Nove testes de regressão do caminho de ditado e clipboard.

### Melhorado

- Cliente do atalho usa somente a biblioteca padrão, sem carregar a interface ou as bibliotecas de IA a cada comando.
- Captura de microfone no Linux usa blocos de 20 ms e tenta primeiro a taxa nativa do dispositivo, com reamostragem para 16 kHz.
- Interface consulta os eventos a cada 20 ms.
- No modo final, os blocos de áudio são concatenados uma única vez e o filtro de voz é executado pelo faster-whisper, evitando trabalho duplicado.
- Histórico redesenhado com lista própria, reprodução do áudio e cópia do texto.
- Formatação da transcrição com pontuação entre cláusulas, parágrafos em pausas longas e quebras antes de âncoras de listas faladas.

### Corrigido

- Timeout de 2 segundos na colagem Linux: os processos de clipboard que permanecem em segundo plano não mantêm mais a chamada esperando pelo fechamento de stdout/stderr.
- Restauração do clipboard ocorre em segundo plano, respeita conteúdo copiado posteriormente pelo usuário e preserva o intervalo de leitura entre colagens consecutivas.
- Aquecimento do Whisper consome o gerador de transcrição e inicializa o VAD antes de liberar a gravação.
- Últimos blocos do mixer são enviados antes do marcador de parada.
- Nova sessão não sobrescreve uma sessão ainda em entrega ou arquivamento; cancelamentos não baixam pendências de outra sessão.
- Atualizações de widgets passam pela thread principal do Tk, evitando acessos de outra thread no Linux.
- Wayland não inicia o listener global de mouse do pynput; os comandos são encaminhados pelo compositor.
- Ctrl+V no Wayland envia explicitamente a tecla V pelo `wtype`.

### Validação

Medições locais em Linux/Hyprland com RTX 4070 Ti SUPER e microfone FIFINE:

| Medição | Antes | Depois |
| --- | ---: | ---: |
| Comando do atalho com caches aquecidos | 272 ms | 23,4 ms, mediana de 12 execuções |
| Chamada isolada ao `wl-copy` | 2.001,7 ms, timeout | 15,7 ms, sucesso |
| Tamanho dos blocos de captura no Linux | 100 ms | 20 ms |

- Colagem completa em um campo GTK nativo de Wayland: 86,8 ms desde o início da operação, com acentos e quebra de linha preservados. Esse tempo não inclui captura, transcrição ou acionamento do atalho.
- Nove testes de regressão aprovados; oito gravações locais produziram o mesmo texto de referência após as otimizações. Um teste com silêncio não produziu texto.
- A precisão do modelo e o tamanho da busca de decodificação foram mantidos. Os resultados são medições desta máquina, não uma promessa de desempenho em todo sistema.

### Compatibilidade

- GPU NVIDIA/CUDA continua obrigatória; não há fallback para CPU.
- Wayland requer `wl-clipboard`, `wtype` e um atalho configurado no compositor. O launcher local chamado `sussurro` e as configurações do compositor não são instalados automaticamente pelo repositório.
- A colagem foi validada em GTK nativo de Wayland. A janela de teste Tk/Xwayland não confirmou inserção; a integração com outros aplicativos precisa ser verificada conforme o ambiente.
- Não houve nova validação de execução no Windows para esta release.

## [0.1.0] — 2026-08-24

Primeira release, voltada ao Windows.

### Adicionado

- Ditado local com Silero VAD e faster-whisper `large-v3` em CUDA/float16.
- Atalho global de mouse com modos alternar e segurar.
- Transcrição simultânea ou ao final; captura de microfone, áudio do PC ou ambos.
- Barra flutuante com onda ao vivo, confirmação e cancelamento.
- Biblioteca de correções exatas e fonéticas, com termos usados como hotwords.
- Histórico com reprodução de áudio e cópia, visualização ao vivo e estatísticas derivadas das sessões.
- Colagem com preservação dos formatos do clipboard no Windows.

[0.2.0]: https://github.com/LucasOl1337/sussurro/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/LucasOl1337/sussurro/releases/tag/v0.1.0
