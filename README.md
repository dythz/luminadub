# LuminaDub

Dublagem de vídeos do inglês para o português do Brasil com a voz do narrador, no seu computador.

**Em desenvolvimento.** A interface e o instalador estão implementados no código. O executável ainda precisa ser compilado e validado em uma instalação limpa. Não há release pública confirmada.

## O aplicativo

- Interface de dublagem, fila, biblioteca e player reaproveitada do motor original.
- Instalador visual que prepara Python 3.11 portátil, PyTorch CUDA 12.6, bibliotecas, FFmpeg e Qwen3-TTS.
- Pasta do ambiente escolhida por você: `C:\LuminaDub`, `D:\LuminaDub`, `G:\Meus programas\LuminaDub` ou outro disco local.
- Python, dependências, downloads, modelos, arquivos temporários, caches, registros e vídeos dentro dessa pasta.
- Etapas concluídas reaproveitadas ao tentar novamente; downloads do modelo retomados pelo Hugging Face.
- Ao abrir novamente, o app inicia o motor local e mostra o carregamento dos modelos.
- Ao fechar, os processos do motor e do instalador iniciados pelo aplicativo são encerrados.

Um pequeno arquivo de preferências no perfil do Windows guarda o caminho do ambiente. A instalação pesada não fica presa ao disco C. A pasta do aplicativo e a pasta do ambiente podem ser diferentes.

## Requisitos

Windows 10/11, x64. NVIDIA com 12 GB de VRAM é a configuração recomendada. Sem NVIDIA, o perfil de CPU é mais lento. Pelo menos 15 GB livres no destino; mais espaço será necessário para os vídeos e modelos baixados depois. Internet durante a instalação e na primeira utilização de modelos ainda não armazenados.

Os pesos de Whisper, Demucs e tradução são baixados quando necessários. O instalador prepara antecipadamente o modelo de voz. O desempenho depende do hardware, do conteúdo e da duração do vídeo.

## Estrutura

| Pasta | Conteúdo |
| --- | --- |
| `app/` | Janela Electron, instalação e gerenciamento do ambiente |
| `backend/` | Motor Python, sem aulas, vozes, modelos ou dados pessoais |
| `site/` | Página de apresentação para GitHub Pages |
| `scripts/` | Preparação do backend com CSS e fontes locais |
| `tests/` | Testes de isolamento, retomada, caminhos e downloads |

## Desenvolvimento

Com Node.js 22 e internet, no Windows:

```powershell
npm install
npm test
npm start
```

O ambiente Python é preparado dentro do próprio aplicativo. Não é necessário instalar Python globalmente.

Para testar apenas o carregamento da janela, sem baixar modelos nem iniciar uma dublagem:

```powershell
npm run test:smoke
```

Para gerar os executáveis:

```powershell
npm run build:windows
```

Saída: `dist/LuminaDub-Setup.exe` e `dist/LuminaDub-Portable.exe`. O pacote contém o motor e a interface; os componentes de IA são baixados na primeira instalação do ambiente. O build também guarda as fontes e o CSS do aplicativo localmente, dispensando o CDN para renderizar a interface instalada.

## Publicação

1. Criar o repositório `dythz/luminadub` e enviar esta pasta, sem `node_modules`, `dist`, `build` nem os dados do projeto original.
2. Nas configurações do GitHub Pages, escolher **GitHub Actions**. O workflow `pages.yml` publica somente `site/`.
3. Executar **Gerar aplicativo Windows** no GitHub Actions para obter os instaladores como artefatos de build.
4. Uma tag `v*` gera uma release em rascunho. Instalar e testar em uma pasta limpa antes de publicá-la.
5. O site consulta a última release pública e oferece o arquivo `LuminaDub-Setup.exe` quando ele realmente existe.

Os instaladores ainda não são assinados digitalmente. O Windows pode apresentar o aviso do SmartScreen.

## Verificação realizada

Nove testes locais passaram: destinos em outros discos e com espaços, rejeição de destinos inválidos, isolamento de caches e variáveis, detecção de ambiente incompleto e movido, reutilização de downloads verificados, validação de origem e SHA-256 e execução literal de argumentos de processos.

**Ainda pendente:** build do Electron, teste visual no aplicativo, instalação limpa dos vários GB do ambiente, teste de dublagem e publicação. Passar nos testes locais não substitui essas verificações.

Veja o andamento em [TASKS.md](TASKS.md).

## Biblioteca de cursos

Importe a pasta inteira do curso para preservar módulos e subpastas. No player, o currículo aparece à esquerda. Ao terminar uma aula ela fica concluída; também é possível marcar ou desmarcar manualmente. O percentual do curso e a posição de reprodução ficam em `data/playback.json` dentro do ambiente escolhido, sem depender da porta local usada pelo aplicativo.

## Site e beta Windows

- Site: https://dythz.github.io/luminadub/
- Beta: https://github.com/dythz/luminadub/releases/tag/v0.1.0-beta.1
- Use o Setup para aberturas recorrentes; o Portable precisa extrair o aplicativo ao abrir.
- O workflow Windows verifica testes, interface fonte e interface empacotada antes de publicar os executáveis e SHA-256.

Os resultados e limites dos testes reais estão em [TEST_RESULTS.md](TEST_RESULTS.md). A tradução técnica e a semelhança da voz continuam sujeitas a revisão.
