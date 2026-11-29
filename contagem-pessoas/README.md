# Contagem de Pessoas — praças de alimentação

PWA mobile-first (instalável em iOS e Android) para contar pessoas por foto, com
detecção YOLO + inferência fatiada SAHI, revisão manual por toque, setores não
sobrepostos, histórico e relatórios. **Precisão acima de velocidade. Sem
reconhecimento facial. Nenhum resultado é simulado.**

| Camada | Tecnologia |
|---|---|
| Frontend | React 18 + TypeScript + Tailwind + Vite + `vite-plugin-pwa` |
| Backend | Python FastAPI + SQLite |
| Detecção | Ultralytics YOLO11x (pessoas) / YOLO de cabeças (opcional) + SAHI |
| Publicação | Docker + Caddy (HTTPS automático, Let's Encrypt) |

## Funcionalidades

- **Captura em resolução original**: `<input capture="environment">` abre a câmera
  nativa (resolução máxima, ao contrário de `getUserMedia`). O arquivo é enviado
  sem recompressão; o servidor guarda os bytes originais e uma cópia JPEG
  (qualidade 95, sem subamostragem de croma) com a orientação EXIF aplicada.
  HEIC/HEIF suportado.
- **Importação de múltiplas fotos**, processadas em fila.
- **Detecção de pessoas** (YOLO11x, classe COCO *person*) e **suporte a modelo
  especializado em cabeças** (`HEAD_MODEL`, ver abaixo).
- **Inferência por fragmentos**: a foto é dividida em fragmentos sobrepostos
  (512 px / 30% em “Precisão máxima”, 800 px / 20% em “Equilibrado”), cada um
  inferido na resolução nativa do modelo, mais uma passada na imagem inteira
  para pessoas grandes.
- **Supressão de duplicatas** (`app/geometry.py`): detecções truncadas por
  bordas internas de fragmentos são descartadas quando contidas em detecção
  maior (IoS ≥ 0,6); detecções completas passam por NMS (IoU 0,5). Caixas
  pequenas completas dentro de caixas grandes são **preservadas** (pessoas
  sentadas parcialmente ocluídas).
- **Marcação numerada individual**, em ordem de leitura; **zoom** por pinça,
  roda do mouse e botões (até 800%).
- **Correção manual por toque**: toque numa marcação remove; toque num espaço
  vazio adiciona; desfazer. Detecções automáticas removidas são guardadas para
  as métricas de falsos positivos.
- **Setores não sobrepostos**: cada setor é contado por **uma única foto de
  referência**. Fotos do mesmo setor **nunca são somadas automaticamente** —
  o setor fica pendente até o usuário escolher a foto. Opcionalmente, desenha-se
  a **região** (polígono) do setor na foto; só marcações dentro dela contam.
- **Contagem consolidada** = soma dos setores; avisos de setores pendentes,
  fotos sem setor e erros.
- **Histórico** de contagens; **relatórios** HTML (imprimível/PDF, com fotos
  anotadas), CSV (com coordenadas de cada marcação) e JSON; foto anotada e original.
- **Teste de precisão**: contagem manual de referência por foto no app (MAE,
  MAPE, RMSE, viés, precisão/revocação estimadas pelas correções) e CLI de
  avaliação em lote.

## Executar localmente

```bash
# Backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python scripts/download_models.py          # baixa yolo11x.pt para models/
uvicorn app.main:app --port 8000

# Frontend (outro terminal) — proxy /api -> :8000
cd frontend && npm install && npm run dev
```

Para testar no celular é preciso HTTPS (exigido para instalar a PWA). Use o deploy
abaixo, ou um túnel HTTPS para a porta do Vite.

Com `npm run build`, o FastAPI serve o frontend de `frontend/dist` (mesma origem).

## Instalar no celular (rodando no seu computador)

O jeito mais rápido, sem servidor nem domínio. O computador faz a detecção; um
túnel gratuito da Cloudflare dá o endereço HTTPS que o celular precisa.

1. Instale o **Docker Desktop** (https://www.docker.com/products/docker-desktop/) e
   abra-o. Recomendado: 8 GB de RAM no computador e ~6 GB livres em disco.
2. Baixe o projeto (branch `claude/charming-ptolemy-az3f8w`): no GitHub,
   **Code → Download ZIP**, e descompacte. Ou `git clone` + `git checkout`.
3. Abra a pasta `contagem-pessoas` e rode:
   - **Windows**: dê dois cliques em `iniciar.bat`
   - **Mac/Linux**: no Terminal, `./iniciar.sh`

   A primeira vez leva de 5 a 15 minutos (baixa Python, PyTorch e o modelo YOLO).
   No fim aparece um link `https://xxxx.trycloudflare.com`.
4. No celular, abra esse link:
   - **iPhone (Safari)**: botão Compartilhar → **Adicionar à Tela de Início**
   - **Android (Chrome)**: menu ⋮ → **Instalar app** (ou “Adicionar à tela inicial”)

Observações:
- O app só funciona enquanto o computador estiver ligado com o Docker rodando.
- **O link muda cada vez que o túnel reinicia.** Se mudar, abra o novo link e
  reinstale o atalho. As contagens não se perdem (ficam no volume `data` do Docker).
  Para um link fixo, use um túnel nomeado da Cloudflare com seu domínio, ou a
  publicação em servidor abaixo.
- Uma foto de 12 MP leva de 1 a 3 minutos em “Precisão máxima” num computador comum
  sem GPU; o app mostra “detectando…” e consulta o resultado sozinho.
- Parar: `docker compose -f docker-compose.local.yml down`.

## Publicação num servidor (VPS) — recomendado

Numa VPS Ubuntu/Debian (ex.: DigitalOcean, Hetzner, Contabo), como root:

```bash
curl -fsSL https://raw.githubusercontent.com/leandrocorreias/teste/claude/charming-ptolemy-az3f8w/contagem-pessoas/deploy/instalar-servidor.sh | sudo bash
```

Instala Docker, cria swap se houver pouca RAM, baixa o código, gera um **código de
acesso** e publica em `https://<ip>.sslip.io` (HTTPS válido, sem precisar de domínio).
Para usar seu domínio: `curl ... | sudo DOMAIN=contagem.seudominio.com.br bash`.
Se as portas 80/443 já estiverem em uso por outro site, o script para sem alterar nada.
Para atualizar, rode o mesmo comando. Requisitos mínimos: 2 GB de RAM (4 GB recomendado).

## Publicação HTTPS manual (servidor com domínio próprio)

```bash
cp .env.example .env       # defina DOMAIN (DNS apontando para o servidor) e ACME_EMAIL
docker compose up -d --build
```

O Caddy obtém e renova o certificado automaticamente, aplica HSTS e aceita uploads
de até 80 MB com timeout de 10 min (inferência de alta precisão em CPU). Os dados
ficam no volume `data`. GPU: troque a imagem base/`TORCH_INDEX` e use `DEVICE=cuda:0`.

**Instalar no celular**: Android/Chrome → menu → “Instalar app”; iOS/Safari →
Compartilhar → “Adicionar à Tela de Início”.

## Modelo de cabeças

Em praças de alimentação os corpos ficam ocultos por mesas e cadeiras; cabeças
continuam visíveis. Não existe peso oficial do Ultralytics para cabeças, então o
app **não inventa resultados**: sem `models/head.pt` a opção fica desabilitada e a
API responde 503. Para treinar (ex.: SCUT-HEAD, CrowdHuman, fotos próprias):

```bash
python scripts/train_head_model.py convert-voc --voc-root SCUT_HEAD_Part_B --out datasets/heads
python scripts/train_head_model.py train --data datasets/heads/data.yaml --epochs 100
cp runs/detect/head/weights/best.pt models/head.pt
```

No Docker, coloque `head.pt` em `backend/models/` (montado em `/custom-models`).

## Testes de precisão

```bash
cd backend && python -m pytest -v
```

- `tests/test_geometry.py`, `tests/test_api.py`: supressão de duplicatas, ROI,
  regra de não somar fotos do mesmo setor, correções, relatórios, ausência de
  simulação quando o modelo falta.
- `tests/test_accuracy.py`: **inferência real** contra contagem manual de
  referência (`tests/data/reference.csv`) e mosaico 3×3 (36 pessoas, muitas
  cortadas por bordas de fragmentos). Resultado atual: 4/4, 2/2 e 35/36.
- Dataset próprio (recomendado — fotos reais das suas praças):
  ```bash
  python -m evaluation.evaluate --dataset evaluation/dataset --annotate saida/ --max-mape 0.10
  ACCURACY_DATASET=evaluation/dataset python -m pytest tests/test_accuracy.py
  ```
  Veja `evaluation/dataset/README.md` para o formato do `reference.csv`.

As imagens de exemplo em `tests/data` são as de demonstração do Ultralytics (não
são praças de alimentação); valide com fotos reais antes de usar em produção.

## Demonstração (sem servidor)

`npm run build:demo` gera em `frontend/dist-demo` a mesma interface com a API rodando no
navegador sobre detecções **reais** gravadas por `python scripts/gerar_demo.py --saida ../frontend/dist-demo`.
Serve para mostrar o layout e a revisão manual; fotos novas não são detectadas na demonstração.

## Privacidade

Somente detecção de pessoas/cabeças (caixas). Não há reconhecimento facial,
identificação nem extração de características biométricas. As fotos ficam apenas
no servidor configurado.

## API (resumo)

`GET/POST /api/surveys`, `GET/PATCH/DELETE /api/surveys/{id}`,
`POST /api/surveys/{id}/sectors`, `PATCH/DELETE /api/sectors/{id}`,
`POST /api/surveys/{id}/photos` (multipart), `POST /api/photos/{id}/detect`,
`PATCH /api/photos/{id}` (setor, foto de referência, região, contagem manual),
`POST /api/photos/{id}/marks`, `DELETE /api/marks/{id}`, `POST /api/marks/{id}/restore`,
`GET /api/surveys/{id}/report.{csv,html,json}`, `GET /api/photos/{id}/{image,thumb,original,annotated.jpg}`,
`GET /api/models`. Documentação interativa em `/docs`.
