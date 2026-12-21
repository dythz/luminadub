# Usar a GPU do Kaggle no LuminaDub

O Kaggle dá GPU grátis (T4 x2 16 GB, P100 16 GB) por até 12 h por sessão e ~30 h/semana.
Ele não roda Docker nem expõe portas, então o caminho é instalar o servidor direto no
notebook e abrir a porta 5000 por um túnel HTTPS (Cloudflare).

> Evite perder tempo: a T4/P100 são placas antigas (sem bfloat16). Use a voz 0.6B em
> fp32 e o perfil `rtx3060`. Para dublar cursos longos, uma 4090 alugada (Vast.ai,
> ~US$0,3/h) termina muito mais rápido. O Kaggle serve bem para testar de graça.

## No Kaggle

1. **Create → New Notebook**.
2. Em **Settings**: **Accelerator = GPU T4 x2** (ou P100) e **Internet = On**.
3. Rode as células abaixo. A primeira instalação leva de 20 a 40 min.

### Célula 1 - código e servidor

```python
# Branch experimental com o paralelismo entre placas (a main ainda não tem).
!git clone -b teste-multigpu https://github.com/dythz/luminadub.git /kaggle/working/luminadub
%cd /kaggle/working/luminadub
!apt-get -qq update && apt-get -qq install -y libsndfile1 sox ffmpeg
%env LUMINADUB_ROOT=/kaggle/working/luminadub-env
%env DUB_PROFILE=rtx3060
%env DUB_QWEN_MODEL=0.6B
%env DUB_QWEN_DTYPE=fp32
# Divide as falas entre as duas T4 (uma cópia da voz em cada placa).
%env DUB_QWEN_PARALLEL=2
!nohup bash runpod/start.sh > /kaggle/working/luminadub.log 2>&1 &
```

### Célula 2 - túnel HTTPS

```python
!curl -L -o /kaggle/working/cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
!chmod +x /kaggle/working/cloudflared
!nohup /kaggle/working/cloudflared tunnel --url http://localhost:5000 > /kaggle/working/cloudflared.log 2>&1 &
```

### Célula 3 - ver a URL e o token

```python
import time, re
time.sleep(30)
print("URL:", re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", open("/kaggle/working/cloudflared.log").read()).group(0))
print(open("/kaggle/working/luminadub.log").read()[-2000:])  # procure CHAVE DO LUMINADUB
```

### Célula 4 - acompanhar (o servidor precisa continuar rodando)

```python
!tail -f /kaggle/working/luminadub.log
```

## No LuminaDub

1. Abra **Este PC ▾** (ou o botão de conexão).
2. Cole a **URL HTTPS do túnel** (`https://....trycloudflare.com`) e o **token** que apareceu nos logs.
3. Clique em **Testar e conectar**.

A fila e a Biblioteca continuam no seu PC; só a dublagem roda na GPU do Kaggle.

## Limites do Kaggle

- **12 h por sessão** e ~30 h de GPU por semana; sessão parada pode ser encerrada.
- Fechar a aba do notebook derruba o servidor e o túnel.
- A URL do túnel muda toda vez; cole a nova no app.
- O disco de trabalho (~20 GB) pode ficar apertado com o ambiente + modelos. Se precisar
  reabrir, dá para salvar `/kaggle/working` como Dataset e reanexar na próxima sessão.
- Sem monitor de custo (é grátis); o monitor do RunPod não se aplica.
