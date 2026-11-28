# LuminaDub 0.3.0 Beta 5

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
