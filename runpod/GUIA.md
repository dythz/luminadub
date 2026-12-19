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

## Outros provedores de GPU

A conexão do LuminaDub não é exclusiva do RunPod: o app aceita qualquer endereço **HTTPS público** que aponte para o servidor do LuminaDub. O RunPod é o mais simples porque já entrega uma URL HTTPS pronta. Nos outros provedores a receita é a mesma:

1. Alugue uma máquina com GPU NVIDIA (24 GB de VRAM ou mais; 48 GB dubla mais rápido).
2. Rode a imagem `ghcr.io/dythz/luminadub-runpod:latest` em Docker, na porta 5000.
3. Exponha a porta 5000 por um **túnel HTTPS**.
4. No app, cole a URL do túnel e o token.

### Onde alugar

| Provedor | Exemplos de placa e preço/hora* | Como roda a imagem | HTTPS |
|---|---|---|---|
| **RunPod** | RTX 4090 ~US$0,34–0,89 · A40 48 GB ~US$0,35–0,59 | Template com a imagem, porta 5000 | Já vem (proxy do Pod) |
| **Vast.ai** | RTX 4090 desde ~US$0,38 · A6000 48 GB | Imagem Docker própria + `-p 5000:5000` | Não: use túnel |
| **Lambda** | A10 24 GB ~US$1,29 · A100 40 GB ~US$1,99 | VM com Docker | Não: use túnel |
| **Paperspace (DigitalOcean)** | A4000 ~US$0,76 · A6000 ~US$1,89 | Máquina com Docker | Não: use túnel |
| **OVHcloud / DigitalOcean GPU** | L4/A10 24 GB ~US$1,00 | Instância com Docker | Não: use túnel |

\* Preços conferidos em dezembro de 2026, por GPU/hora e sem impostos; mudam sempre, confira no site do provedor. Placas de 24 GB usam o perfil `gpu24`; 48 GB ou mais usam `gpu48`.

### Rodar a imagem em Docker

No terminal da máquina alugada (com driver NVIDIA recente e Docker):

```bash
docker run -d --gpus all -p 5000:5000 \
  -e LUMINADUB_TOKEN=UM_TOKEN_LONGO_SEU \
  -v /workspace/luminadub:/workspace/luminadub \
  ghcr.io/dythz/luminadub-runpod:latest
```

Sem `LUMINADUB_TOKEN`, o token é gerado sozinho e aparece em `docker logs <container>`, na linha **CHAVE DO LUMINADUB**. Ele precisa ter de 32 a 256 caracteres, só letras, números, `-` e `_`.

### Túnel HTTPS (quando o provedor só dá IP:porta)

O app recusa `http://` porque o token viaja no cabeçalho. O túnel resolve isso e não precisa abrir porta no roteador da máquina alugada.

**Cloudflare Tunnel** (grátis, sem conta no modo rápido):

```bash
curl -L -o cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
chmod +x cloudflared
./cloudflared tunnel --url http://localhost:5000
```

Ele mostra uma URL tipo `https://algo-aleatorio.trycloudflare.com` - é essa que vai no app. A URL muda cada vez que o túnel abre.

Alternativas: `ngrok http 5000` (conta gratuita) ou **Tailscale Funnel** (`tailscale funnel 5000`, URL fixa).

### Conectar no app

Em **Este PC ▾**, cole a URL HTTPS do túnel e o token. O app testa o endereço e só conecta se for mesmo um servidor LuminaDub. O monitor de GPU/custo é específico do RunPod; nos outros provedores acompanhe pelo painel deles.

> O túnel expõe o servidor à internet. A proteção é o token: não compartilhe a URL junto com ele.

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
