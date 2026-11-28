# Andamento — LuminaDub

Atualizado em 28/11/2026. Registro do trabalho verificado nesta sessão.

- [x] Preservar o projeto original e criar o repositório separado dythz/luminadub.
- [x] Criar e publicar o site no GitHub Pages.
- [x] Conferir a página pública e a prévia interativa em desktop e celular.
- [x] Implementar instalador visual com ambiente em qualquer disco local.
- [x] Instalar o aplicativo e o ambiente completo no G:, com Python, CUDA, FFmpeg e modelos.
- [x] Reabrir e reutilizar o ambiente preparado.
- [x] Corrigir cliques bloqueados pelo player invisível.
- [x] Corrigir geração da referência de voz com Numba.
- [x] Dublar e reproduzir trecho de 25 segundos; sete etapas concluídas em 55 segundos.
- [x] Testar fila real de duas aulas, com módulos e subpastas preservados na exportação.
- [x] Implementar currículo à esquerda, conclusão automática/manual e progresso persistente.
- [x] Verificar conclusão e retomada após reiniciar com uma porta local diferente.
- [x] Adicionar logo própria ao executável, instalador e atalhos; build anterior passou no GitHub.
- [x] Publicar instalador beta 0.1.0 com hashes e smoke test do aplicativo empacotado.
- [x] Preparar tela Este PC/RunPod, URL HTTPS, token de serviço e armazenamento protegido no Windows.
- [x] Testar a tela real de conexão, rejeição de URL inválida e retorno ao modo local.
- [x] Adicionar autenticação ao servidor remoto e guia de preparação do Pod.
- [x] Preparar pacote de servidor com verificação SHA-256 e extração validada.
- [x] Passar em 26 testes automatizados locais (14 Node e 12 Python).
- [x] Confirmar beta 0.2.0 com conexão RunPod, Setup, Portable e pacote de servidor publicados no GitHub.
- [ ] Configurar conta/Pod do usuário e executar teste real na GPU alugada.
- [ ] Avaliar cursos longos e qualidade de tradução/voz em conteúdo técnico.
- [ ] Exercitar interrupção de download de modelos em uma instalação real.

A execução em RunPod ainda não foi validada em hardware remoto. O aplicativo não aluga GPUs nem encerra a cobrança automaticamente.

## Beta 0.3

- [x] Implementar detecção de nova versão e de nova build da mesma versão, com download verificado e confirmação de instalação.
- [x] Bloquear instalação enquanto há envios ou fila local ativos.
- [x] Implementar exclusão de curso/módulo, removendo também cópias dubladas organizadas e legendas.
- [x] Implementar cancelamento de vídeo, pasta e fila, com marcador persistente e interrupção do worker próprio.
- [x] Testar cancelamento em processo isolado e continuação do próximo item.
- [x] Passar em 34 testes automatizados locais.
- [x] Confirmar build e publicação da beta 0.3 no GitHub (Actions 46168880616).
- [ ] Testar os cliques e o instalador de atualização no PC quando o controle nativo estiver disponível.

## Beta 0.3.0-beta.2

- [x] Substituir confirmações nativas de exclusão e cancelamento por modal no tema do LuminaDub.
- [x] Adicionar foco inicial em Voltar, Escape para cancelar e bloqueio de confirmação duplicada.
- [x] Verificar interface fonte e empacotada no GitHub e publicar beta 2 (Actions 46169881254).
- [ ] Confirmar aviso e instalação da beta 2 a partir da beta 1 no PC do usuário.

## Beta 0.3.0-beta.3

- [x] Substituir avisos de atualização do Windows por janela própria no tema do aplicativo.
- [x] Restringir respostas IPC à janela de atualização, com retorno seguro ao fechar.
- [x] Verificar os avisos de download, instalação e erro na interface fonte e empacotada do GitHub (Actions 46170750868).
- [ ] Confirmar instalação da nova build no PC do usuário.

- [x] Beta 4: abrir o aviso à frente do app e iniciar a verificação três segundos após a interface estar pronta.

## Beta 0.3.0-beta.5 — pausa

- [x] Pausar e retomar a fila em pontos seguros, mantendo o worker e o progresso.
- [x] Salvar a escolha de pausa no ambiente e impedir novos itens enquanto pausada.
- [x] Excluir o tempo pausado do limite de execução e da estimativa do worker.
- [x] Testar retomada, cancelamento pausado, persistência e callbacks paralelos.
- [x] Confirmar build e publicação da beta 5 (Actions 46172425440).

## Beta 0.4 — ferramentas de curso

- [x] Persistir a fila completa e recuperar itens que ainda não começaram.
- [x] Gerar prévia da primeira fala antes do processamento completo do curso.
- [x] Editar e refazer uma fala isolada, com remontagem e recuperação de substituições interrompidas.
- [x] Limpar temporários de aulas ociosas com estimativa, preservando materiais de edição.
- [x] Monitorar conexão, fila e Pod com API v2 de leitura e credenciais protegidas.
- [x] Confirmar testes e publicação da beta 0.4 (Actions 46186760496).
- [ ] Exercitar geração de prévia/correção com GPU real e monitor com conta RunPod do usuário.
