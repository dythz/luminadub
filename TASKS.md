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
- [x] Passar nos nove testes locais de ambiente e instalador.
- [ ] Gerar os arquivos `.exe` com Electron.
- [ ] Validar a interface no navegador e no aplicativo real.
- [ ] Testar a instalação limpa e a retomada de um download real.
- [ ] Testar uma dublagem completa pelo novo aplicativo.
- [ ] Criar/publicar o repositório `dythz/luminadub`.
- [ ] Publicar uma release validada e ativar o GitHub Pages.
- [ ] Conferir o download e entregar o link público funcionando.

## Bloqueios observados

- O acesso direto à rede deste ambiente falhou; o Electron não está no cache local (`ENOTCACHED`). O build não foi executado.
- O repositório `dythz/luminadub` já foi criado pelo usuário e está acessível. Publicação do código e build pelo GitHub Actions em andamento.
- A conexão à prévia em `localhost` foi bloqueada; o link informado anteriormente não deve ser usado como entrega.
