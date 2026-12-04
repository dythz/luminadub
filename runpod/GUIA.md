# Conectar o LuminaDub ao RunPod

O aplicativo continua no Windows. A GPU e os arquivos de processamento ficam no seu Pod. Esta integração usa um Pod por hora e um token próprio do LuminaDub; não precisa da chave de administração da sua conta RunPod.

## 1. Preparar sua conta e escolher o Pod

Crie sua conta no [RunPod](https://console.runpod.io/). Confira o preço exibido no console antes de alugar. O LuminaDub não cria Pods, não compra créditos e não desliga o aluguel automaticamente.

Para o primeiro teste, escolha **uma GPU NVIDIA com 24 GB ou mais de VRAM**, um template PyTorch com Python 3.10–3.12 e CUDA compatível com PyTorch 2.7.1/cu128. O aplicativo ajusta o perfil de processamento à GPU detectada. A integração ainda precisa de validação numa GPU alugada; não há garantia de um tempo específico por aula.

Configure um **Network Volume** montado em `/workspace` para manter modelos, ambiente e vídeos ao trocar ou recriar o Pod. Reserve espaço para o ambiente e os vídeos; 60 GB é um ponto de partida, não um limite automático. Armazenamento também pode ser cobrado.

Em **Expose HTTP Ports**, adicione `5000`. Use a URL HTTPS do serviço, no formato `https://ID-5000.proxy.runpod.net`.

## 2. Jeito mais rápido: imagem pronta do LuminaDub (recomendado)

A imagem `ghcr.io/dythz/luminadub-runpod:latest` já vem com o servidor, as bibliotecas e os modelos (voz, Whisper, tradução e separação de áudio). O Pod liga e o servidor sobe em segundos: não instala nem baixa nada. O GitHub gera a imagem de novo a cada mudança no servidor.

1. No RunPod, abra **Secrets → Create Secret**. Nome: `luminadub_token`. Valor: uma senha longa sua, com 16 caracteres ou mais. Essa é a chave do app.
2. Abra **My Templates → New Template** e preencha:
   - **Container Image:** `ghcr.io/dythz/luminadub-runpod:latest`
   - **Container Start Command:** deixe vazio.
   - **Container Disk:** 30 GB. **Volume Mount Path:** `/workspace`.
   - **Expose HTTP Ports:** `5000`.
   - **Environment Variables:** `LUMINADUB_TOKEN` = `{{ RUNPOD_SECRET_luminadub_token }}`.
3. Faça **Deploy** com esse template, a GPU e, se quiser guardar os vídeos e o progresso do curso entre Pods, o seu Network Volume.
4. Na aba **Logs**, espere aparecer `Listening at: http://0.0.0.0:5000`.
5. No LuminaDub, cole a URL `https://ID-DO-POD-5000.proxy.runpod.net` e a chave do Secret. Marque **Lembrar conexão**.

Essa imagem não tem Jupyter nem Web Terminal. O acompanhamento é pela aba **Logs**.

## 2a. Template com instalação automática

Crie o template uma vez só. Depois, cada Pod criado a partir dele instala tudo e sobe o servidor sozinho, sem usar o terminal. Na primeira vez, ele instala as bibliotecas e baixa os modelos para o volume. Os modelos (~6 GB) vêm de uma release do próprio GitHub (`runpod-models-v1`), ao mesmo tempo que as bibliotecas são instaladas. Assim não esbarram no limite de velocidade do Hugging Face e não é preciso token do HF. Se essa release não estiver disponível, o servidor baixa do Hugging Face como antes.

1. No RunPod, abra **Secrets → Create Secret**. Nome: `luminadub_token`. Valor: uma senha longa sua, com 16 caracteres ou mais. Essa é a chave que você cola no LuminaDub, e ela é a mesma em todos os Pods.
2. Abra **My Templates → New Template** e preencha:
   - **Container Image:** `runpod/pytorch:2.2.0-cu1320-torch280-ubuntu2404`, a mesma imagem PyTorch que você já usa.
   - **Container Start Command:**
     ```
     bash -c "curl -fsSL https://raw.githubusercontent.com/dythz/luminadub/main/runpod/bootstrap.sh | bash"
     ```
   - **Container Disk:** 30 GB ou mais. **Volume Mount Path:** `/workspace`.
   - **Expose HTTP Ports:** `8888,5000`. **Expose TCP Ports:** `22`.
   - **Environment Variables:** `LUMINADUB_TOKEN` = `{{ RUNPOD_SECRET_luminadub_token }}`.
3. Para usar, faça **Deploy** escolhendo esse template, a GPU e o seu Network Volume.
4. Abra a aba **Logs** do Pod. As linhas `[luminadub]` mostram o progresso. Na primeira vez, a instalação leva de 10 a 20 minutos. Nas próximas, o ambiente já está no volume e o servidor sobe em poucos minutos. Ele está pronto quando aparecer `Listening at: http://0.0.0.0:5000`.
5. No LuminaDub, cole a URL `https://ID-DO-POD-5000.proxy.runpod.net` e a chave do Secret. Marque **Lembrar conexão**.

Se você não criar o Secret, o servidor gera uma chave e mostra na aba Logs, na linha `CHAVE DO LUMINADUB`. Essa chave fica salva no volume e continua a mesma nos próximos Pods.

O que o script faz fica gravado em `/workspace/luminadub/logs/pod-start.log`. Jupyter e SSH continuam funcionando normalmente.

## 2b. Jeito manual: pelo terminal

No terminal do Pod, prepare as ferramentas do template se necessário:

```bash
apt-get update
apt-get install -y git curl ffmpeg sox libsndfile1 python3-venv build-essential
```

Em Python 3.12, o script instala o Rust sozinho na primeira vez, porque ele é necessário para compilar uma dependência de áudio.

Baixe o código público e inicie:

```bash
git clone https://github.com/dythz/luminadub.git /workspace/luminadub-source
bash /workspace/luminadub-source/runpod/start.sh
```

O script baixa o pacote oficial `LuminaDub-Server.zip`, verifica seu SHA-256, cria o ambiente isolado em `/workspace/luminadub/runtime` e instala as bibliotecas. Os modelos são baixados na primeira utilização e reutilizados a partir do volume.

Se o pacote ainda não estiver disponível, aguarde o [build do GitHub](https://github.com/dythz/luminadub/actions). Não é necessário instalar Electron no Pod.

O token fica em `/workspace/luminadub/connection-token.txt`. Abra esse arquivo no terminal ou gerenciador de arquivos do seu Pod e copie o conteúdo diretamente para o aplicativo. **Não coloque o token em links, issues ou no repositório.** Mantenha o terminal do servidor ativo, ou use uma sessão `tmux` configurada no seu template.

## 3. Conectar pelo Windows

1. No LuminaDub, clique em **Este PC ▾** e escolha a conexão RunPod. Na primeira preparação, use **Usar uma GPU no RunPod**.
2. Cole a URL HTTPS da porta 5000 e o token do arquivo criado no Pod.
3. Clique em **Testar e conectar ao RunPod**. O programa confere a identidade e a autenticação do servidor antes de abrir a interface.
4. Importe os vídeos ou a pasta do curso. Os arquivos serão enviados ao seu Pod por HTTPS, processados na GPU remota e organizados na biblioteca do Pod.
5. Baixe os vídeos ou o ZIP do curso para guardá-los no PC. O progresso do curso permanece no volume do Pod.

Se marcar **Lembrar conexão**, o token é protegido pelo armazenamento seguro do Windows. Ele não é inserido na página nem em URLs. Trocar para **Este PC** reutiliza seu ambiente local; conclua uma fila local antes de mudar de modo.

## 4. Reabrir e encerrar

Nas próximas sessões, ligue um Pod com o mesmo volume e execute o script novamente. Se o ID do Pod mudar, atualize a URL no aplicativo. O token e os modelos são reutilizados se o volume permanecer disponível.

**Fechar o LuminaDub não interrompe a cobrança do RunPod.** Acompanhe o Pod no console, baixe o que precisa e use os controles do RunPod para encerrar o uso. Confira as condições de cobrança de GPU e armazenamento antes de parar ou excluir recursos.

## Diagnóstico

- **Token inválido:** confira o arquivo `connection-token.txt`; não use a API key da conta RunPod.
- **Não conecta:** confira se o Pod está ligado, se o script terminou a instalação e se a porta HTTP 5000 está exposta.
- **Modelos carregando:** a primeira execução baixa vários GB. A interface pode abrir antes do fim do carregamento.
- **Pod novo:** o domínio muda com o ID. Aponte o app para o serviço do novo Pod.
- **Terminal fechou:** retome a sessão do servidor; o aplicativo não instala nem controla o Pod por conta própria.

Referências oficiais: [portas HTTP](https://docs.runpod.io/pods/configuration/expose-ports), [volumes persistentes](https://docs.runpod.io/storage/network-volumes).

## Atualizar o servidor do Pod

O atualizador do Windows não troca o servidor remoto. Conclua ou cancele a fila do Pod, interrompa o servidor no terminal, atualize o checkout e inicie novamente:

```bash
cd /workspace/luminadub-source
git pull --ff-only
bash runpod/start.sh
```

O script usa o pacote da release correspondente, confere SHA-256 e reutiliza o ambiente e os modelos do volume quando as dependências não mudaram. Os novos controles de cancelar a fila e excluir pastas aparecem na interface servida pelo Pod atualizado.
