# LuminaDub 0.4.0 Beta 16

- Corrigido: com a janela menor, os botões do topo passavam por cima das abas Dublar, Fila e Biblioteca. Agora o topo se ajeita sozinho: o medidor da GPU, o status e o nome do app somem aos poucos quando falta espaço, e o botão da placa vira só o ícone.

# LuminaDub 0.4.0 Beta 15

- Nova tela de abertura: antes de carregar qualquer coisa, o app pergunta o que você vai fazer. **Dublar** liga a IA na placa de vídeo. **Assistir** abre a Biblioteca com a placa desligada. **Os dois** dubla a fila enquanto você assiste. Aulas que ficaram na fila esperam a sua escolha; sem resposta em 30 segundos, a fila continua.
- Só assistir: um curso pode entrar na Biblioteca sem ser dublado, com o áudio original e a legenda .srt que vem junto. No app do PC o vídeo não é copiado: ele toca direto da pasta do curso. Depois, o botão "Dublar o curso" põe essas aulas na fila sem enviar de novo.
- Dublar e assistir: as aulas já aparecem na Biblioteca em inglês enquanto esperam na fila. Cada uma troca sozinha para a versão dublada quando fica pronta, no mesmo ponto em que você parou.
- Placa em descanso (botão no topo): a fila não começa aulas novas e os modelos saem da placa de vídeo. A aula que já está dublando termina antes. No modo GPU RunPod, a fila para de mandar aulas ao Pod (para parar de pagar, dê Stop no Pod no RunPod).
- RunPod: agora dá para reiniciar o Pod (ou trocar a imagem) no meio da fila. As aulas que já tinham sido enviadas adiantadas e se perderam no Pod são enviadas de novo sozinhas, em vez de aparecer "O Pod perdeu esta aula".

# LuminaDub 0.4.0 Beta 14

- Corrigido: na beta 13, toda aula mandada para a GPU do RunPod falhava na hora com "'extract' is not in list". Era um erro no novo painel de etapas. Agora o painel acende as etapas certas, e um erro nele nunca mais derruba a aula.
- RunPod: em placas de 24 GB ou mais, a voz agora é gerada em lotes de até 32 falas de uma vez, em vez de uma por vez. Numa 3060 isso já quase dobrou a velocidade da voz; na A40 deve render mais. Reinicie o Pod para pegar a imagem nova. Para voltar ao modo antigo, use a variável DUB_QWEN_BACKEND=faster no Pod.
- RunPod: a sincronização das falas usa vários núcleos do processador ao mesmo tempo (numa aula de teste caiu de 21 s para 6 s), e o adiantamento da próxima aula da fila voltou a funcionar. Juntos, deixam a placa de vídeo parada por menos tempo entre uma aula e outra.

# LuminaDub 0.4.0 Beta 13

- Dublando na GPU do RunPod, o painel agora acende cada etapa (transcrever, traduzir, gerar voz...) e mostra o tempo decorrido e a previsão. Antes ficava só a barra geral, com "Decorrido: 0s".
- Corrigido no Pod: toda aula falhava na hora com "can only test a child process". Reinicie o Pod para ele pegar a imagem nova.
- Corrigido no Pod: em placas grandes (como a A40), a geração de voz travava em 57% com a placa em 100%. As 3 cópias da voz em paralelo ficavam presas; agora é uma por vez.

# LuminaDub 0.4.0 Beta 12

- Novo modo GPU RunPod: ao conectar um Pod, a fila, a biblioteca e o progresso continuam neste PC. Só a dublagem roda na placa de vídeo do RunPod, e cada aula pronta volta sozinha para a pasta do curso, como se tudo rodasse aqui. Enquanto uma aula dubla, as próximas já vão sendo enviadas para o Pod.
- Para voltar a dublar no PC, clique em "Usar este PC" na tela de conexões.
- A porta 5000 do Pod agora mostra uma página com a URL HTTPS e o token de conexão, prontos para copiar. Por segurança, o token só aparece até o app conectar pela primeira vez (ou por 1 hora depois que o Pod liga).

# LuminaDub 0.4.0 Beta 11

- O aviso de atualização aparece logo que a versão é publicada. Antes, a lista do GitHub demorava cerca de 1 hora para mostrar a versão nova e o aviso não vinha.
- Corrigido: depois de fechar o app à força (ou de ele travar), uma parte do motor continuava aberta segurando os modelos na placa de vídeo e deixando a dublagem seguinte mais lenta. Agora ela fecha junto.

# LuminaDub 0.4.0 Beta 10

- Corrigido: os vídeos da Biblioteca não tocavam enquanto a fila dublava ou um curso estava sendo enviado. O envio agora usa menos conexões ao mesmo tempo, sobrando espaço para assistir as aulas durante a dublagem.

# LuminaDub 0.4.0 Beta 9

- Corrigido: ao mandar um curso inteiro, o envio travava depois da 6ª aula e o app podia parar de responder. Cada aula enviada deixava uma conexão de progresso aberta, e o navegador do app só permite 6. Agora só a aula que está dublando tem essa conexão; as outras são acompanhadas pela fila.

# LuminaDub 0.4.0 Beta 8

- Corrigido: o app às vezes não abria e mostrava "O motor demorou demais para iniciar", e os vídeos não carregavam. Com o disco ocupado (downloads, envio de um curso grande), o motor pode levar mais de 3 minutos para carregar; agora o app espera até 10 minutos enquanto o motor estiver iniciando.
- O registro (backend.log) agora mostra quando o motor começou a abrir e em quantos segundos ficou pronto.

# LuminaDub 0.4.0 Beta 7

- Legendas em português agora acompanham a voz dublada. Antes, quando uma fala em português ficava mais longa e empurrava as seguintes, a legenda aparecia adiantada, cada vez mais ao longo do vídeo.
- Legendas nunca aparecem duas ao mesmo tempo, ficam em no máximo 2 linhas, e frases que começam com número ("2 vezes...") não são mais cortadas ao meio.
- Layout mais simples: a aba Dublar tem só o título, a área de arrastar os vídeos e o botão. Tradutor, motor de voz, voz e separar vocais ficam em **Opções avançadas** (o padrão já é o recomendado). Sem brilhos e grade de fundo.

As legendas corrigidas valem para os vídeos dublados a partir desta versão.

# LuminaDub 0.4.0 Beta 6

- Qualidade da voz: nenhuma opção fica bloqueada. Em placas com pouca memória a **Voz melhor** pode ser escolhida, com o aviso de que pode ficar lenta ou travar.

# LuminaDub 0.4.0 Beta 5

- Depois de atualizar, o LuminaDub abre uma vez na tela **Qualidade da voz** com um aviso: mostra a placa, o modelo de voz indicado para ela e quanto tempo leva um vídeo de 5 minutos.
- Se a voz instalada usa mais memória do que a placa tem folga (ex.: RTX 2060 de 6 GB com o modelo 1.7B), o aviso indica a **Mais leve**, mas a pessoa pode continuar com a atual.

# LuminaDub 0.4.0 Beta 4

- Instalação: nova etapa **Qualidade da voz**. O instalador reconhece a placa (de GTX 10 até RTX 50 e placas de nuvem) e mostra quanto tempo leva para dublar um vídeo de 5 minutos em cada opção.
- **Voz melhor** (Qwen3-TTS 1.7B) ou **Mais leve** (0.6B). A recomendada vem marcada; nada fica bloqueado: se a placa tem pouca memória para a opção, aparece só um aviso.
- A escolha vale para o motor também, e dá para trocar depois pela mesma tela (baixa só o modelo novo).

# LuminaDub 0.4.0 Beta 3

- Placas de 6 a 10 GB (RTX 2060, 2070, 3050, 3070, 4060): novo perfil `gpu8`, escolhido sozinho pela memória da placa.
- Nessas placas o instalador baixa o modelo de voz Qwen3-TTS 0.6B (~2,6 GB na placa, contra ~4,5 GB do 1.7B), que cabe junto do resto. A voz fica um pouco menos natural.
- Placas de 12 GB ou mais continuam com o modelo 1.7B, sem mudança.
- Ajustes manuais: `DUB_PROFILE`, `DUB_QWEN_MODEL` (0.6B ou 1.7B) e `DUB_QWEN_DTYPE=fp32` (para placas antigas se o bfloat16 ficar lento).

# LuminaDub 0.4.0 Beta 1

- Fila salva em disco, recuperando itens ativos e pendentes ao reabrir.
- Prévia da primeira fala do primeiro vídeo, antes de iniciar o curso completo.
- Correção de uma fala com geração isolada, prévia e remontagem sem sintetizar todas as outras vozes.
- Limpeza seletiva de temporários com estimativa de espaço, preservando modelos, entradas, resultados e segmentos de edição.
- Painel RunPod com conexão, fila e consulta de Pod/tarifa pela API v2, usando chave de leitura protegida no Windows.

As prévias ainda executam as etapas de preparação do primeiro vídeo. A correção preserva o vídeo anterior até a nova montagem ficar pronta. Aulas antigas cujos segmentos foram apagados precisam ser geradas novamente para permitir substituição de fala.

O monitor requer chave com pods:read, configurada em Conexão. A estimativa usa a tarifa atual e o tempo desde a inicialização do Pod; não é a fatura e não inclui armazenamento. Esta versão não cria nem desliga GPUs.

Pausar fila e Retomar fila: a dublagem aguarda um ponto seguro, preserva o processamento em memória e bloqueia os próximos vídeos. A interface distingue Pausando de Pausado. Os envios podem continuar; a pausa não conta no limite de processamento.

A verificação automática começa três segundos após abrir a interface; o aviso aparece no centro, à frente do aplicativo, sem depender do botão no topo.

Avisos de atualização, instalação e erro agora usam uma janela própria no tema escuro do LuminaDub.

Confirmações de exclusão e cancelamento integradas ao visual escuro do aplicativo, com botões claros, foco por teclado e Escape para voltar. Esta build também permite testar o aviso de atualização a partir da beta 0.3.0-beta.1.

Dublagem local do inglês para português do Brasil com a voz do narrador.

- Instalador para Windows 10/11 de 64 bits, com seleção da pasta do aplicativo.
- Ambiente de IA em qualquer disco local: Python, PyTorch CUDA, FFmpeg, modelos e caches.
- Faster-Whisper large-v3-turbo e Faster-Qwen3-TTS com aceleração NVIDIA.
- Importação de cursos com módulos e subpastas preservados.
- Biblioteca com currículo à esquerda do vídeo, retomada e conclusão de aulas salvas no ambiente.
- Ícones próprios do LuminaDub no executável, instalador e atalhos.
- Correções de upload e extração da referência de voz verificadas em dublagem real na RTX 3060 de 12 GB.

Baixe `LuminaDub-Setup.exe` para instalar. O Portable extrai o aplicativo ao abrir; o Setup é recomendado para aberturas recorrentes. O ambiente e os modelos são baixados na primeira execução.

Beta: traduções técnicas e a voz podem precisar de revisão. A primeira preparação exige internet e pelo menos 15 GB livres no disco selecionado. Cursos longos podem exigir mais espaço. Confira os hashes em `SHA256SUMS.txt`.

## Conexão RunPod (experimental)

O app permite escolher Este PC ou RunPod, testar a URL HTTPS e autenticar o servidor com token próprio do LuminaDub. Credenciais salvas usam a proteção do Windows. O modo remoto não exige baixar os modelos no PC.

O pacote `LuminaDub-Server.zip` contém o servidor sem modelos e sem dados de usuários. Prepare um Pod seguindo [runpod/GUIA.md](https://github.com/dythz/luminadub/blob/main/runpod/GUIA.md).

Esta versão não cria, aluga ou desliga Pods. Fechar o aplicativo não encerra a cobrança. A conexão e a autenticação foram testadas com testes automatizados; a execução em uma GPU alugada ainda depende da configuração do Pod do usuário.

## Atualizações, limpeza e cancelamento

- O aplicativo verifica novas builds ao abrir e oferece download/instalação com SHA-256 verificado. Também detecta recompilações da mesma versão. A fila local precisa estar parada antes de instalar.
- Cursos e módulos podem ser excluídos da biblioteca, incluindo vídeos dublados, legendas organizadas e progresso. Arquivos originais e uploads de entrada são preservados.
- Cancelamento de vídeo pendente ou em andamento, pasta da fila e fila inteira; itens cancelados não voltam automaticamente após reiniciar.
- Quem está na versão 0.2 precisa instalar esta versão uma vez para receber o verificador de atualizações. Versões futuras serão oferecidas pelo próprio aplicativo.
