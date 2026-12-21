# Usar a GPU do Kaggle no LuminaDub

O Kaggle dá GPU grátis (T4 x2 16 GB, P100 16 GB) por até 12 h por sessão e ~30 h/semana.
Ele não roda Docker nem expõe portas, então o caminho é instalar o servidor direto no
notebook e abrir a porta 5000 por um túnel HTTPS (Cloudflare).

> A T4/P100 são placas antigas (sem bfloat16): use `DUB_QWEN_DTYPE=fp32`. A voz 1.7B
> em fp32 ocupa ~9 GB por placa - com as duas T4 e uma cópia em cada, cabe nos 16 GB.
> Se der falta de VRAM, reduza `DUB_QWEN_BATCH` (ex.: 4) ou use `DUB_PROFILE=rtx3060`.
> Para dublar cursos longos, uma 4090 alugada (Vast.ai, ~US$0,3/h) termina muito
> mais rápido; o Kaggle serve bem para testar de graça.

## No Kaggle

1. **Create → New Notebook**.
2. Em **Settings**: **Accelerator = GPU T4 x2** (ou P100) e **Internet = On**.
3. Rode as células abaixo. A primeira instalação leva de 20 a 40 min.

### Célula 0 - Python 3.11 (o do Kaggle é 3.13, novo demais)

```python
!pip install -q uv
!uv python install 3.11
import os, subprocess
os.environ['LUMINADUB_PYTHON'] = subprocess.check_output(['uv','python','find','3.11'], text=True).strip()
print(os.environ['LUMINADUB_PYTHON'])
```

### Célula 1 - código e servidor

```python
# Branch experimental com o paralelismo entre placas (a main ainda não tem).
!git clone -b teste-multigpu https://github.com/dythz/luminadub.git /kaggle/working/luminadub
%cd /kaggle/working/luminadub
!git log --oneline -1
!apt-get -qq update && apt-get -qq install -y libsndfile1 sox ffmpeg
# /kaggle/temp não entra no limite de 20 GB do working. Confira o espaço:
!df -h /kaggle/temp /kaggle/working | tail -2
%env LUMINADUB_ROOT=/kaggle/temp/luminadub-env
# Reaproveita o PyTorch CUDA que o Kaggle já tem (economiza ~8-10 GB).
%env LUMINADUB_REUSE_SYSTEM=1
# Sem DUB_PROFILE: detecta a T4 (16 GB) sozinho -> perfil gpu24.
%env DUB_QWEN_MODEL=1.7B
# T4 é Turing: não tem bfloat16 nativo, então fp32 (mais VRAM, mas estável).
%env DUB_QWEN_DTYPE=fp32
# Divide as falas entre as duas T4 (uma cópia da voz em cada placa).
%env DUB_QWEN_PARALLEL=2
# O Kaggle não aceita "&": sobe em segundo plano pelo próprio Python.
import subprocess
log = open('/kaggle/working/luminadub.log', 'w')
subprocess.Popen(['bash', 'runpod/start.sh'], stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
print('iniciado; acompanhe pela célula 3')
```

> Se `/kaggle/temp` também estiver apertado no seu `df`, troque `LUMINADUB_ROOT` para
> `/kaggle/working/luminadub-env`: só o reaproveitamento do torch já economiza o maior pedaço.

Depois que a instalação das bibliotecas terminar, libere o cache do pip:

```python
!du -sh /kaggle/temp/luminadub-env/cache/pip 2>/dev/null
!rm -rf /kaggle/temp/luminadub-env/cache/pip
```

### Célula 2 - túnel HTTPS

```python
!curl -L -o /kaggle/working/cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
!chmod +x /kaggle/working/cloudflared
import subprocess
log = open('/kaggle/working/cloudflared.log', 'w')
subprocess.Popen(['/kaggle/working/cloudflared', 'tunnel', '--url', 'http://localhost:5000'], stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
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
