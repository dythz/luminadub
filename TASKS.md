# Andamento — LuminaDub

Atualizado em 28/11/2026. Esta lista registra o trabalho realizado; não representa um processo executando em segundo plano.

- [x] Ler o plano completo e as instruções de design do Emil.
- [x] Criar o novo repositório local separado do projeto original.
- [x] Criar a primeira versão da página de apresentação.
- [x] Criar a interface visual do instalador.
- [x] Implementar o seletor da pasta do ambiente em qualquer disco local.
- [x] Direcionar Python, modelos, cache e arquivos temporários para essa pasta.
- [x] Implementar os downloads, instalação por etapas e tentativa de retomada.
- [x] Implementar a abertura do motor local e o encerramento dos processos próprios.
- [x] Preparar os workflows de build Windows e GitHub Pages.
- [x] Passar nos dez testes locais de ambiente e instalador.
- [x] Gerar os arquivos `.exe` com Electron (Setup e Portable confirmados em `dist/`).
- [ ] Validar a interface no navegador e no aplicativo real.
- [x] Abrir o aplicativo empacotado e verificar visualmente a tela do instalador.
- [x] Confirmar reconhecimento da RTX 3060 de 12 GB e bloqueio por falta de espaço no C:.
- [x] Escolher ambiente no G: e baixar/extrair o Python portátil.
- [x] Instalar o aplicativo pelo NSIS em uma pasta de teste no G:.
- [x] Baixar e instalar PyTorch CUDA no ambiente novo.
- [x] Concluir o download e instalação real de PyTorch, bibliotecas, FFmpeg e modelo de voz.
- [x] Fechar e reabrir o aplicativo instalado, reaproveitando o ambiente preparado.
- [x] Corrigir o indicador de GPU para aceitar temperatura com casas decimais (3 testes passaram).
- [x] Gerar ícones da logo para executável, instalador e atalhos (nova compilação pendente).
- [x] Corrigir o player invisível que interceptava os cliques na versão empacotada.
- [x] Confirmar abertura do seletor, seleção do arquivo e envio real à fila.
- [x] Concluir a dublagem do trecho de 25 segundos: 55s, sete etapas, player e legendas verificados (TEST_RESULTS.md).
- [ ] Testar a instalação limpa e a retomada de um download real.
- [x] Testar uma dublagem completa pelo novo aplicativo usando o trecho autorizado de 25 segundos.
- [x] Criar/publicar o repositório `dythz/luminadub`.
- [ ] Publicar uma release validada e ativar o GitHub Pages.
- [ ] Conferir o download e entregar o link público funcionando.

## Bloqueios observados

- O build foi concluído pelo usuário no terminal normal. Foram confirmados `LuminaDub-Setup.exe` (107.473.075 bytes) e `LuminaDub-Portable.exe` (95.934.327 bytes). O pacote inclui backend, CSS e fontes locais.
- O teste automático do executável terminou com código `-2147483645`, sem diagnóstico nos logs. A abertura visual e a instalação limpa ainda precisam ser verificadas; a causa dessa saída não foi confirmada.
- O lançamento pelo desktop funcionou e a interface foi conferida. O teste de abertura via terminal restrito não representa a abertura normal no Windows.
- O repositório `dythz/luminadub` já foi criado pelo usuário e está acessível. Publicação do código e build pelo GitHub Actions em andamento.
- A conexão à prévia em `localhost` foi bloqueada; o link informado anteriormente não deve ser usado como entrega.

- [x] Corrigir extração da referência de voz: remover NUMBA_DISABLE_JIT forçado e confirmar síntese real.
- [ ] Melhorar tradução dos termos técnicos de composição e testar cursos longos.
- [x] Implementar biblioteca de cursos com aulas à esquerda e progresso persistente (LIBRARY_PLAN.md).

- [x] Testar fila real com duas aulas e subpasta; exportação de vídeos e legendas preservou os caminhos.
- [x] Ativar GitHub Pages com origem GitHub Actions.
