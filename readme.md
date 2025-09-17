# 📑 Split Image Tool

Este projeto fornece uma ferramenta simples em **Python** para dividir imagens em colunas iguais ou em blocos de largura fixa. Inclui um `run.bat` que trata da instalação do Python, criação de ambiente virtual e instalação das dependências automaticamente.

---

## 🚀 Funcionalidades

* Divide uma imagem em **partes verticais iguais** (número definido pelo utilizador).
* Divide uma imagem em **colunas de largura fixa** (ex.: 1040 px).
* Suporte a múltiplos formatos de imagem (`png`, `jpg`, `jpeg`, `webp`, `tif`, `bmp`).
* Criação automática de `split_image.ini` com valores por omissão.
* Logs gravados em ficheiro (`logs/run_split.log`) e mostrados na consola.
* Pasta de saída organizada por imagem e opcionalmente por execução (`runs/run_YYYYMMDD_HHMMSS`).
* Dependências mínimas: `Pillow` e `tqdm`.

---

## 📂 Estrutura do Projeto

```
├── entrada/              # Onde colocar as imagens de entrada
├── saidas_split/         # Saídas geradas (divisões)
├── logs/                 # Logs de execução
├── run.bat               # Script de arranque (cria venv, instala deps, executa)
├── requirements.txt      # Dependências do Python
├── split_image.py        # Script principal em Python
└── split_image.ini       # Configuração (auto-gerado)
```

---

## ⚙️ Configuração (split\_image.ini)

```ini
[split]
input_image = entrada\imagem.png
output_dir = saidas_split
ask_parts = true
num_parts = 5
distribute_remainder = true
format = png
clean_outputs = false
run_subfolder = false
fixed_width =
log_path = logs\run_split.log
```

### Chaves principais

* **input\_image** → caminho da imagem.
* **output\_dir** → pasta raiz para guardar resultados.
* **ask\_parts** → se `true`, pergunta nº de partes ao correr.
* **num\_parts** → nº de partes default.
* **distribute\_remainder** → distribui pixels extra de forma equilibrada.
* **fixed\_width** → se definido (ex.: 1040), ignora `num_parts`.
* **clean\_outputs** → se `true`, apaga saídas anteriores.
* **run\_subfolder** → se `true`, cria subpasta `runs/run_YYYYMMDD_HHMMSS/`.

---

## ▶️ Utilização

### Método rápido (interativo)

1. Coloca a imagem em `entrada/` com nome `imagem.png`.
2. Duplo-clique em `run.bat`.
3. O script pergunta quantas partes queres.

### Com argumentos

```bash
run.bat --image entrada/minha.png --parts 6
run.bat --image entrada/minha.png --fixed 1040
run.bat --image entrada/minha.png --parts 8 --clean
```

### Saída esperada

```
saidas_split/
  minha/
    parte_000.png
    parte_001.png
    ...
```

---

## 🛠️ Dependências

* **Python 3.12+** (instalado automaticamente via `winget` se não existir).
* **Pillow** (imagem).
* **tqdm** (barra de progresso, opcional).

Instaladas automaticamente por:

```bash
pip install -r requirements.txt
```

---

## 📝 Licença

Uso livre para fins pessoais e educativos.
