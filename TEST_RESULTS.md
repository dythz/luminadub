# Teste real no Windows — 28/11/2026

Aplicativo instalado pelo NSIS no disco G:, com ambiente Python, modelos e caches também no G:. Testado na RTX 3060 de 12 GB.

## Resultado

Trecho de 25 segundos do vídeo autorizado pelo usuário, sem modificar o original. Projeto de teste: `272b6ba08469`.

- Upload pela interface e entrada na fila: passou.
- Extração, separação de voz, transcrição e tradução: passaram; 78 palavras e 7 falas.
- Clonagem e geração de voz Qwen: passou após remover a desativação forçada do JIT do Numba. A configuração anterior causava `'function' object has no attribute 'get_call_template'`.
- Sincronização e montagem: passaram. Atraso médio de 0,09 s e máximo de 0,31 s; duas falas precisaram de ajuste além do intervalo original.
- Tempo total indicado pelo aplicativo: 55 segundos, incluindo preparação da referência de voz.
- Saída validada: MP4 H.264, 1280 × 720, 25 segundos, áudio AAC estéreo de 44,1 kHz, 720.975 bytes. Decodificação pelo FFmpeg sem erro, áudio presente.
- Reprodução na biblioteca: vídeo e legendas em português exibidos no player; posição avançou durante a reprodução.
- Testes automatizados: 10 Node e 3 Python, todos passaram.

## Correções verificadas

O player fechado interceptava cliques porque `.theater` sobrescrevia a classe `hidden`. Adicionada regra explícita `.theater.hidden`. O seletor, upload, início da fila e abertura do resultado foram exercitados na interface real.

## Limites e pendências

- Teste funcional de um trecho curto; cursos longos e filas de subpastas ainda precisam de teste.
- A tradução Opus-MT contém construções literais e termos técnicos inadequados, como tradução de “Nuke” como palavra comum. Qualidade editorial e semelhança da voz não foram aprovadas por avaliação auditiva humana.
- Biblioteca com currículo e conclusão implementada e exercitada no teste de curso abaixo.
- A versão instalada recebeu os arquivos corrigidos para este teste. Os instaladores antigos em `dist` precisam ser reconstruídos para distribuir essas correções.
- O teste de terminal restrito não substitui a abertura normal no desktop, que funcionou.

## Teste de curso e progresso

- Importada pela interface uma pasta de teste com duas aulas de 6 segundos, incluindo `02. Composição/01. Nós`.
- Ambas concluíram as sete etapas e foram exportadas com vídeos e legendas nos caminhos relativos esperados.
- O currículo à esquerda mostrou os dois módulos e a subpasta; ao terminar a primeira aula, marcou Concluída e 50% do curso.
- A conclusão e a posição foram gravadas em `data/playback.json` no ambiente do G:.
- A persistência, os valores inválidos e a independência entre aulas passaram em três novos testes Python. Total: 16 testes automatizados.

## Conexão RunPod — testes sem GPU alugada

- Interface de conexão aberta no Electron instalado; URL fora do domínio permitido rejeitada antes de uma conexão; retorno ao backend local confirmado.
- 14 testes Node e 12 Python passaram: origem HTTPS, credenciais somente em cabeçalhos para o Pod selecionado, rejeição de redirecionamento da sondagem, identidade do serviço, token exigido em uploads e vídeos, SHA-256 e rejeição de caminhos de extração inválidos.
- A conclusão manual, conclusão automática e retomada foram verificadas no app local após reiniciar com outra porta.
- Nenhum Pod foi alugado e nenhum vídeo foi enviado à nuvem nesta sessão. O teste ponta a ponta na GPU remota permanece pendente.

- GitHub Actions 46164323078: validação Linux, testes Windows, interface fonte, build e interface empacotada passaram; beta 0.2.0 publicada com pacote do servidor e hashes.

## Beta 0.3 — atualizações, exclusão de pastas e cancelamento

- 17 testes Node e 17 Python passaram localmente.
- O teste de execução usa o loop real de JobQueue e um worker CPU isolado: cancelou um vídeo em andamento e outro pendente, substituiu os canais do processo e concluiu o terceiro item, sem publicar os cancelados.
- Testes de limpeza removeram saída, hardlink da biblioteca e legendas, preservando entrada e outro curso; prefixos de pasta e travessias inválidas foram verificados.
- O atualizador detectou uma nova build da mesma versão, rejeitou regressão e instalador de outra origem/digest incorreto e verificou novamente o arquivo antes da instalação.
- A conexão de controle nativo do Windows ficou indisponível nesta sessão. O teste interativo por cliques e a instalação real de uma atualização permanecem pendentes; o smoke test do Electron no GitHub valida os controles de fila, pasta e atualização com um servidor simulado.

- GitHub Actions 46168880616: validação Linux, 34 testes Windows, interface fonte, build e interface empacotada passaram. Beta 0.3.0-beta.1 publicada com Setup, Portable, servidor, update.json e SHA256SUMS; os cinco arquivos foram confirmados como uploaded na API do GitHub.

## Beta 0.3.0-beta.2 — confirmação visual

- Os 17 testes Node passaram; scripts alterados passaram na verificação de sintaxe.
- Smoke test ampliado para abrir e fechar os modais reais de exclusão de pasta, vídeo e cancelamento da fila, verificar tema escuro, foco em Voltar e bloqueio de duplicação, sem executar exclusões.
- Controle nativo do Windows continua indisponível; aviso e instalação reais da atualização ainda dependem do teste no PC.

- GitHub Actions 46169881254 passou: validação Linux, 34 testes no Windows, modais na interface fonte e empacotada, instaladores e manifesto de atualização. Beta 0.3.0-beta.2 pública com cinco arquivos uploaded.
- A consulta direta à API no terminal local falhou com ENOTFOUND api.github.com; o conector confirmou a release, mas a detecção/instalação pelo app instalado ainda precisa ser exercitada no PC.

## Beta 0.3.0-beta.3 — avisos de atualização

- 17 testes Node passaram; sintaxe dos novos scripts verificada.
- Smoke test ampliado para verificar tema escuro, mensagem literal, foco inicial, resposta do botão e Escape nas janelas de download, instalação e erro.
- O usuário mostrou o aviso real da beta 2 detectada na versão anterior; download e instalação ainda não confirmados.

- Beta 4: Actions 46170750868 passou em Linux, 34 testes Windows, interface fonte e empacotada, incluindo as novas janelas de atualização. Release pública 0.3.0-beta.4 confirmada com Setup, Portable, servidor, update.json e hashes. A verificação automática inicia três segundos após a interface estar pronta; a janela modal recebe foco à frente do app. Instalação real pelo usuário permanece pendente.

## Beta 0.3.0-beta.5 — pausa

- Testes com worker CPU real verificam progresso parado, mesmo processo após retomar, próximos itens bloqueados, pausa persistente, tempo pausado fora do limite e cancelamento enquanto pausado.
- Callbacks paralelos compartilham um único intervalo de pausa para não duplicar a contagem de tempo.
- Smoke test ampliado para Pausar fila/Retomar fila e aviso de estado. Teste de pausa com inferência real na GPU permanece pendente.

- Actions 46172425440 passou: Linux, 17 testes Node e 21 Python no Windows, interface fonte e empacotada com controles de pausa e retomada. Beta 0.3.0-beta.5 pública com os cinco arquivos uploaded. A execução anterior ficou presa no smoke test; o modo de teste agora registra falhas no terminal, encerra sem caixa nativa e tem limite de 90 segundos.

## Beta 0.4 — fila durável e ferramentas de curso

- Testes de recuperação verificam ordem, itens sem etapa iniciada e exclusão de tarefas canceladas/concluídas da recuperação.
- Testes com sintetizador simulado verificam uma única fala gerada, outras falas intactas, prévia sem alteração da aula, falha sem substituir o original e recuperação de substituição interrompida.
- O worker real com etapas simuladas confirma que a prévia inicial para na tradução e gera apenas a primeira fala.
- Limpeza ignora projetos ocupados e preserva entradas, vídeo final, referências e segmentos.
- Monitor RunPod verifica endpoint fixo, rejeição de redirecionamento de credenciais, filtragem de campos e estimativa distinta de tarifa quando parado.
- Geração real por GPU, instalação interativa e leitura de uma conta RunPod real permanecem pendentes.

- Teste de mídia real com FFmpeg e áudio sintético: alterou apenas a segunda fala, manteve a primeira e o vídeo anterior intactos até aplicar. A remontagem gerou MP4 H.264/AAC de 4 segundos e 596.695 bytes; decodificação sem erro. Apenas a síntese de voz foi simulada neste teste.
- A primeira execução do smoke test falhou porque a verificação seguinte começava antes do evento de fechamento do modal anterior; o teste agora aguarda esse evento.

- Actions 46186760496 passou em Linux, 19 testes Node e 32 Python no Windows, interface fonte, build e interface empacotada. Release 0.4.0-beta.1 pública confirmada com Setup, Portable, servidor, update.json e SHA256SUMS uploaded.
