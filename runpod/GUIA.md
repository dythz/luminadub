# Usar uma GPU do RunPod no LuminaDub

A fila, a biblioteca, o player e o progresso dos cursos continuam no seu PC. Só a dublagem roda na placa de vídeo do RunPod. O app envia cada aula para o Pod, o Pod dubla, e o vídeo dublado e as legendas voltam sozinhos para a pasta do curso no seu PC. Enquanto uma aula dubla, as próximas já vão sendo enviadas.

Você não precisa da chave de administração da sua conta RunPod. A conexão usa um token próprio do LuminaDub.

> **Fechar o LuminaDub não desliga o Pod nem para a cobrança.** Quando terminar, clique em **Stop** no Pod pelo site do RunPod.

## O que você precisa

- App LuminaDub **0.4.0 Beta 12 ou mais nova** instalado e preparado no seu PC (modo Este PC). O modo híbrido usa o ambiente local para guardar a fila e a biblioteca.
- Conta no [RunPod](https://console.runpod.io/) com créditos. Confira o preço por hora no console antes de alugar.
- Uma GPU NVIDIA com **24 GB de VRAM ou mais**. A **A40 (48 GB)** é uma boa escolha de custo.

## 1. Criar o template (uma vez só)

No RunPod, abra **My Templates → New Template** e preencha:

| Campo | Valor |
|---|---|
| **Template Name** | `LuminaDub` |
| **Container Image** | `ghcr.io/dythz/luminadub-runpod:latest` |
| **Container Start Command** | deixe vazio |
| **Container Disk** | `30 GB` |
| **Volume Disk** | `40 GB` |
| **Volume Mount Path** | `/workspace` |
| **Expose HTTP Ports** | `5000` |
| **Environment Variables** | opcional, veja abaixo |

Salve o template.

A imagem já vem com o servidor, as bibliotecas e todos os modelos (voz, Whisper, tradução e separação de áudio). O Pod não instala nem baixa nada: os modelos ficam prontos em menos de 1 minuto depois que o container liga. A imagem é gerada de novo pelo GitHub a cada mudança no servidor.

### Token fixo (opcional)

Sem configurar nada, o Pod gera um token sozinho e mostra na porta 5000. Se preferir um token que não muda entre Pods:

1. Em **Secrets → Create Secret**, crie `luminadub_token` com uma senha longa sua: de 32 a 256 caracteres, usando só letras, números, `-` e `_`.
2. No template, em **Environment Variables**, adicione `LUMINADUB_TOKEN` = `{{ RUNPOD_SECRET_luminadub_token }}`.

O token do LuminaDub é diferente da API key da sua conta RunPod. Nunca cole a API key no app.

## 2. Ligar o Pod

1. Em **Pods → Deploy**, escolha a GPU e o template **LuminaDub**.
2. Clique em **Deploy On-Demand**.
3. Aguarde. Na primeira vez, o RunPod baixa a imagem (cerca de 20 GB), o que pode levar alguns minutos. Na aba **Logs → System** aparece `Pull complete` e depois `start container`.
4. Na aba **Logs → Container**, o servidor está pronto quando aparecer `Subindo o servidor na porta 5000`. Sem token fixo, logo acima aparece o quadro **CHAVE DO LUMINADUB**.

## 3. Pegar a URL e o token

Na aba **Connect** do Pod, clique em **HTTP Service → porta 5000**. Abre uma página do LuminaDub com:

- **URL HTTPS do Pod**, no formato `https://ID-DO-POD-5000.proxy.runpod.net`
- **Token de conexão do LuminaDub**. Clique nele para mostrar.

Cada um tem um botão **Copiar**.

Por segurança, o token só aparece nessa página até o app conectar pela primeira vez, ou por até 1 hora depois que o Pod liga. Depois disso, sem token fixo, ele continua na aba **Logs → Container**, na linha **CHAVE DO LUMINADUB**. Com token fixo, ele é o valor do seu Secret. Reiniciar o Pod também mostra o token de novo na página.

## 4. Conectar o app

1. No LuminaDub, clique em **Este PC ▾** no topo.
2. Cole a **URL HTTPS** e o **token**.
3. Marque **Lembrar conexão** para não precisar colar de novo. O token fica cifrado pelo Windows.
4. Clique em **Testar e conectar ao RunPod**.

O app reinicia o motor local e passa a mostrar **GPU RunPod ▾** no topo. A partir daí é só usar como sempre: adicione a pasta do curso e clique em Iniciar. A fila mostra o progresso de cada aula no Pod, e cada aula pronta aparece na sua Biblioteca.

Para voltar a dublar na sua placa, abra **GPU RunPod ▾** e clique em **Usar este PC**.

## 5. Desligar

Quando a fila terminar, clique em **Stop** no Pod pelo site do RunPod. As aulas prontas já estão no seu PC.

Ao ligar de novo, o ID do Pod pode mudar. Nesse caso, a URL muda também: pegue a nova na porta 5000 e atualize no app. Se você usa o token fixo do Secret, o token continua o mesmo.

## Atualizar o servidor do Pod

O atualizador do app não muda o Pod. Para pegar uma versão nova do servidor, reinicie o Pod: com `:latest`, o RunPod confere a imagem ao ligar e baixa a nova se houver. Se ele disser `Image is up to date` e você souber que saiu uma versão nova, use **Edit Pod** e salve de novo para forçar o download.

## Problemas comuns

- **"Authentication required" no navegador:** é normal em qualquer endereço do Pod que não seja a página inicial. Use a página da porta 5000 sem nada depois da barra.
- **Token inválido:** copie de novo pela porta 5000 ou pela linha CHAVE DO LUMINADUB nos Logs. Não use a API key da conta RunPod.
- **Não conecta:** confira se o Pod está ligado, se a porta 5000 está exposta no template e se `Subindo o servidor na porta 5000` já apareceu nos Logs.
- **Pod reiniciando sem parar com "LUMINADUB_TOKEN precisa ter de 32 a 256 caracteres":** o Secret está curto, tem caracteres não permitidos ou o nome no template está errado. Corrija o Secret ou remova a variável para o Pod gerar um token.
- **Aula com erro:** abra **Logs → Container**, procure por `Traceback` e mande um print das linhas do erro.
- **Placa em 0% por muito tempo** na aba Telemetry: a fila do Pod está parada. Confira a aba Fila no app.

Referências oficiais: [portas HTTP](https://docs.runpod.io/pods/configuration/expose-ports), [templates](https://docs.runpod.io/pods/templates/overview).

## Instalação sem a imagem pronta (avançado)

Só é útil se você precisar de Jupyter ou SSH no mesmo Pod. É mais lenta: instala as bibliotecas e baixa cerca de 6 GB de modelos na primeira vez.

- **Container Image:** `runpod/pytorch:2.2.0-cu1320-torch280-ubuntu2404`
- **Container Start Command:**
  ```
  bash -c "curl -fsSL https://raw.githubusercontent.com/dythz/luminadub/main/runpod/bootstrap.sh | bash"
  ```
- **Expose HTTP Ports:** `8888,5000`. **Expose TCP Ports:** `22`. **Volume Mount Path:** `/workspace`.

O script instala tudo em `/workspace` e reaproveita nas próximas vezes. O andamento fica em `/workspace/luminadub/logs/pod-start.log`. Pelo terminal, o mesmo pode ser feito com:

```bash
git clone https://github.com/dythz/luminadub.git /workspace/luminadub-source
bash /workspace/luminadub-source/runpod/start.sh
```
