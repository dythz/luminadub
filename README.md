<p align="center">
  <a href="https://dythz.github.io/luminadub/">
    <img src="./site/assets/mark.svg" width="96" height="96" alt="Logo do LuminaDub">
  </a>
</p>

<h1 align="center">LuminaDub</h1>

<p align="center">
  <strong><a href="https://dythz.github.io/luminadub/">Acessar o site oficial</a></strong> ·
  <a href="https://github.com/dythz/luminadub/releases">Baixar para Windows</a>
</p>

Dublagem do inglês para português do Brasil com a voz de quem narra - e uma voz própria para cada pessoa que fala, quando há mais de uma. Aplicativo Windows com fila, biblioteca de cursos, player e legendas.

- [Site oficial](https://dythz.github.io/luminadub/)
- [Downloads](https://github.com/dythz/luminadub/releases)
- [Configurar RunPod](runpod/GUIA.md)
- [Resultados dos testes](TEST_RESULTS.md)

## Este PC

O instalador prepara Python 3.11, PyTorch CUDA, FFmpeg e o modelo de voz. Escolha a pasta do ambiente em qualquer disco local. Python, modelos, caches e vídeos ficam nela; apenas pequenas preferências ficam no perfil do Windows.

Windows 10/11 x64, NVIDIA com 6 GB de VRAM ou mais (12 GB recomendada) e pelo menos 15 GB livres para começar.

Prefira um **SSD** para a pasta do ambiente: num HD, abrir o aplicativo e carregar os modelos leva bem mais tempo (o LuminaDub lê os pesos em sequência para amenizar, mas o disco é o limite). No Windows, uma exclusão do **Windows Defender** para essa pasta também ajuda na abertura.

O LuminaDub olha a placa e ajusta tudo sozinho:

| VRAM | Perfil | Modelo de voz | O que muda |
|---|---|---|---|
| 6–10 GB (RTX 2060, 2070, 3050, 3070, 4060) | `gpu8` | Qwen3-TTS 0.6B (~2,6 GB) | voz um pouco menos natural, cabe na placa; modelos parados saem da memória |
| 12 GB (RTX 3060) | `rtx3060` | Qwen3-TTS 1.7B (~4,5 GB) | descarrega modelos entre etapas, Whisper int8 |
| 16–24 GB | `gpu24` | 1.7B | tudo carregado, 2 falas ao mesmo tempo |
| 32 GB ou mais | `gpu48` | 1.7B | tudo carregado, 3 falas ao mesmo tempo |

Na instalação, a tela **Qualidade da voz** mostra a sua placa, quanto tempo leva um vídeo de 5 minutos em cada opção e deixa você escolher entre **Voz melhor** (1.7B) e **Mais leve** (0.6B). Só o modelo escolhido é baixado. Para forçar: `DUB_PROFILE=gpu8`, `DUB_QWEN_MODEL=1.7B` ou `DUB_QWEN_DTYPE=fp32`. Vídeos e modelos adicionais precisam de mais espaço. A primeira preparação exige internet. Nas próximas aberturas o ambiente é reutilizado.

Transcrição com Faster-Whisper large-v3-turbo, voz com Faster-Qwen3-TTS, tradução com Opus-MT e separação com Demucs.

## GPU do RunPod

Use a placa de vídeo de um Pod do RunPod como se ela estivesse no seu PC. A fila, a biblioteca, o player e o progresso continuam no computador; só a dublagem roda no Pod. Cada aula é enviada por HTTPS, dublada na GPU remota e volta sozinha para a pasta do curso, com as legendas. Enquanto uma aula dubla, as próximas já vão sendo enviadas.

A imagem pronta `ghcr.io/dythz/luminadub-runpod:latest` já traz o servidor e todos os modelos, então o Pod fica pronto em poucos minutos sem instalar nada. A porta 5000 do Pod mostra uma página com a URL HTTPS e o token de conexão para copiar. Em **Este PC ▾**, cole os dois e conecte.

O passo a passo completo está no [guia do RunPod](runpod/GUIA.md). A mesma conexão funciona em outros provedores de GPU alugada (Vast.ai, Lambda, Paperspace...): basta rodar a imagem em Docker e expor a porta 5000 por um túnel HTTPS - o guia tem a comparação e o passo a passo. A conexão lembrada usa o armazenamento protegido do Windows. O aplicativo não cria, aluga nem desliga máquinas: **fechar o app não encerra a cobrança.**

## Cursos e biblioteca

Importe a pasta inteira para preservar módulos e subpastas. O currículo aparece à esquerda do vídeo. A aula é concluída automaticamente ao terminar; é possível marcar e desmarcar manualmente. Percentual e posição ficam em `data/playback.json` no ambiente de processamento, independentemente da porta local.

## Desenvolvimento

Com Node.js 22 no Windows, dentro desta pasta:

```powershell
npm ci
npm test
npm start
```

No Prompt de Comando, use `cd /d "G:\AI DUBBING\luminadub"` para trocar também o disco.

```powershell
npm run test:smoke
npm run build:windows
```

O build gera Setup e Portable em `dist/`, com backend, CSS e fontes locais. O Setup é recomendado para aberturas recorrentes; o Portable extrai o aplicativo ao abrir.

## Publicação

O GitHub Pages publica `site/`. O workflow Windows valida os testes, a sintaxe do script Linux, a interface fonte e a interface empacotada. Depois gera os executáveis, o pacote do servidor e `SHA256SUMS.txt`, e publica a beta. O workflow **Imagem do RunPod** gera `ghcr.io/dythz/luminadub-runpod` (com os modelos) a cada mudança no servidor. Os instaladores ainda não têm assinatura digital.

## Estado da beta

Instalação real no G:, reabertura, dublagem completa de 25 segundos, fila de duas aulas com subpasta, reprodução e conclusão persistente foram exercitadas no Windows. Os testes de autenticação remota e do pacote do servidor usam serviços simulados, sem alugar GPU.

Traduções técnicas e semelhança da voz ainda precisam de revisão. Cursos longos e GPUs diferentes exigem validação adicional. A imagem pronta já liga e carrega os modelos numa A40 do RunPod; a dublagem completa por ela e o modo em que a biblioteca fica no PC (novo na beta 12) ainda estão em validação. Veja [TASKS.md](TASKS.md).

## Atualizações, cancelamento e limpeza

A partir da beta 0.3, o app verifica novas builds ao abrir e periodicamente. Em **Atualizações**, você também pode verificar manualmente, baixar e escolher quando instalar. O instalador é validado por SHA-256; a instalação espera os envios e a fila local ficarem parados. Uma recompilação da mesma versão é identificada pelo commit e pela data da build.

Quem está numa versão anterior precisa instalar a beta 0.3 uma vez para receber o verificador. No Portable, a atualização abre o Setup; use o aplicativo instalado para continuar na versão nova. Para publicar uma nova versão, altere `package.json` e `package-lock.json`; o workflow usa a versão para nomear a release e gera `update.json` automaticamente.

Na Fila, **Cancelar vídeo**, **Cancelar pasta** e **Cancelar toda a fila** interrompem os itens selecionados. O processamento em andamento é interrompido no worker do aplicativo e os demais itens continuam. O cancelamento é persistido para não retomar o item ao reiniciar.

Na Biblioteca, **Excluir pasta** e **Excluir módulo** removem os vídeos dublados, legendas, cópias organizadas e progresso correspondentes, após confirmação. Os arquivos originais e as cópias de entrada dos projetos são preservados. Uma pasta com trabalho ativo precisa ter a fila concluída ou cancelada antes da exclusão.

O atualizador do Windows não muda o Pod. Para o Pod receber o servidor novo, reinicie-o com a imagem `:latest`, conforme `runpod/GUIA.md`.

### Pausar e retomar

Na aba Fila, use **Pausar fila** e **Retomar fila**. A pausa é cooperativa: pode aguardar um ponto seguro da etapa atual. Enquanto isso, a interface mostra **Pausando…**; depois, **Fila pausada**. O processamento continua do ponto mantido em memória ao retomar, e os próximos vídeos aguardam. Os envios podem continuar. A escolha de manter a fila pausada fica salva no ambiente. Com a GPU do RunPod, pausar no app também pausa a fila do Pod.

## Ferramentas da beta 0.4

- **Recuperação da fila:** itens em andamento e aguardando são gravados no ambiente; ao reabrir, o programa respeita a pausa e retoma as etapas ainda necessárias.
- **Gerar prévia de voz:** selecione um vídeo ou curso e use o botão ao lado de Iniciar. Apenas o primeiro vídeo é preparado; a primeira fala traduzida gera um áudio para ouvir na fila. A seleção continua disponível para iniciar o curso completo.
- **Corrigir fala:** abra uma aula no player, escolha a fala, edite o texto e gere uma prévia. Ao aplicar, só aquela voz é sintetizada; a sincronização e a montagem do vídeo são refeitas. Aulas antigas sem segmentos de voz precisam ser geradas novamente.
- **Limpar temporários:** mostra uma estimativa conservadora de espaço recuperável em aulas concluídas e ociosas. Mantém entradas, resultados, modelos e materiais essenciais para futuras correções.
- **Vozes por pessoa:** o áudio é analisado e cada pessoa que fala ganha uma voz clonada própria na dublagem. Com uma pessoa só (o caso comum das aulas), nada muda. A contagem aparece no progresso da transcrição.
- **Pastas na Biblioteca:** crie coleções ("NK", "Módulos 2024"), mova um curso pelo botão de pasta do cartão e filtre a Biblioteca por elas. Excluir a pasta não apaga nenhum curso.
- **Dicionário de pronúncia:** em Opções avançadas, troque como a IA fala nomes e termos técnicos (ex.: ComfyUI → cômfi you ai). Só a voz muda; as legendas continuam com o texto original.
- **Prioridade na fila:** aulas que ainda esperam podem subir uma posição ou ir direto para o topo, pelo botão na linha da aula.
- **Diagnóstico:** o botão no topo confere placa, perfil, PyTorch/CUDA, FFmpeg, modelos, disco, fila e conexão, com o resultado pronto para copiar.
- **Painel RunPod:** acompanha conexão, trabalhos e GPU. Vincule em Conexão uma chave da conta com permissão `pods:read` para consultar o Pod e a tarifa em `GET https://api.runpod.io/v2/pods/{id}`. A chave é cifrada no Windows e não é enviada ao servidor do Pod. A estimativa considera a tarifa atual desde a última inicialização e exclui armazenamento; consulte a fatura no RunPod. Não há aluguel ou desligamento automático.

Com a GPU do RunPod, a fila, a biblioteca e o progresso ficam no PC. Corrigir fala e prévia de voz rodam na placa do PC.
