# -*- coding: utf-8 -*-
"""
SplitImage (POO, estável para batch):
- Varre 'entrada/' e, por imagem, mostra menu:
  [E] Partes iguais | [F] Largura fixa | [S] Saltar | [Q] Terminar
- Linha de comandos para 1 imagem: --image --parts/--fixed
- INI auto-gerado/atualizado
- Logs em consola e logs/run_split.log
"""

from __future__ import annotations
import argparse
import configparser
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from datetime import datetime
from typing import List, Tuple, Optional
import shutil

try:
    from PIL import Image
except ImportError:
    print("Falta a dependência 'Pillow'. Corre o run.bat para instalar.")
    raise SystemExit(1)

APP_NAME = "split_image"
INI_NAME = "split_image.ini"
SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


# ============================ Config ============================

class AppConfig:
    def __init__(self) -> None:
        self.input_dir = Path("entrada")
        self.output_dir = Path("saidas_split")
        self.input_image = Path("entrada") / "imagem.png"  # compat single-image
        self.ask_parts = True
        self.num_parts = 5
        self.distribute_remainder = True
        self.fmt = "png"
        self.clean_outputs = False
        self.run_subfolder = False
        self.fixed_width: Optional[int] = None
        self.log_path = Path("logs") / "run_split.log"

    @classmethod
    def load_or_create(cls, ini_path: Path) -> "AppConfig":
        d = cls()
        cfg = configparser.ConfigParser()

        if not ini_path.exists():
            cls._write_ini(ini_path, d)
            print(f"[{APP_NAME}] Criado {ini_path} com valores por omissão.")
            return d

        cfg.read(ini_path, encoding="utf-8")
        g = lambda k, default: cfg.get("split", k, fallback=str(default))

        c = cls()
        c.input_dir = Path(g("input_dir", c.input_dir))
        c.output_dir = Path(g("output_dir", c.output_dir))
        c.input_image = Path(g("input_image", c.input_image))
        c.ask_parts = g("ask_parts", "true").lower() in {"1", "true", "yes", "sim"}
        c.num_parts = max(1, int(g("num_parts", c.num_parts)))
        c.distribute_remainder = g("distribute_remainder", "true").lower() in {"1", "true", "yes", "sim"}
        fmt = g("format", c.fmt).lower()
        c.fmt = "tif" if fmt == "tiff" else fmt
        c.clean_outputs = g("clean_outputs", "false").lower() in {"1", "true", "yes", "sim"}
        c.run_subfolder = g("run_subfolder", "false").lower() in {"1", "true", "yes", "sim"}
        fw = g("fixed_width", "").strip()
        c.fixed_width = int(fw) if fw.isdigit() else None
        c.log_path = Path(g("log_path", c.log_path))

        # garantir pastas
        c.input_dir.mkdir(parents=True, exist_ok=True)
        c.output_dir.mkdir(parents=True, exist_ok=True)
        c.log_path.parent.mkdir(parents=True, exist_ok=True)

        return c

    @staticmethod
    def _write_ini(path: Path, c: "AppConfig") -> None:
        cp = configparser.ConfigParser()
        cp["split"] = {
            "input_image": str(c.input_image),
            "input_dir": str(c.input_dir),
            "output_dir": str(c.output_dir),
            "ask_parts": str(c.ask_parts).lower(),
            "num_parts": str(c.num_parts),
            "distribute_remainder": str(c.distribute_remainder).lower(),
            "format": c.fmt,
            "clean_outputs": str(c.clean_outputs).lower(),
            "run_subfolder": str(c.run_subfolder).lower(),
            "fixed_width": "" if c.fixed_width is None else str(c.fixed_width),
            "log_path": str(c.log_path),
        }
        with path.open("w", encoding="utf-8") as f:
            cp.write(f)


# ============================ Logging ============================

class LogFactory:
    @staticmethod
    def configure(log_path: Path) -> None:
        root = logging.getLogger()
        for h in list(root.handlers):
            root.removeHandler(h)
        root.setLevel(logging.INFO)
        fmt = logging.Formatter("[%(asctime)s] %(levelname)s - %(message)s")

        ch = logging.StreamHandler()
        ch.setFormatter(fmt)
        root.addHandler(ch)

        fh = RotatingFileHandler(str(log_path), maxBytes=512_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)


# ============================ Estratégias ============================

class EqualPartsStrategy:
    def __init__(self, n: int, distribute: bool = True) -> None:
        if n <= 0:
            raise ValueError("n deve ser >= 1")
        self.n = n
        self.distribute = distribute

    def spans(self, width: int) -> List[Tuple[int, int]]:
        base = width // self.n
        resto = width % self.n
        x = 0
        out: List[Tuple[int, int]] = []
        for i in range(self.n):
            w = base + (1 if self.distribute and i < resto else 0)
            out.append((x, x + w))
            x += w
        if out:
            out[-1] = (out[-1][0], width)
        return out


class FixedWidthStrategy:
    def __init__(self, w: int) -> None:
        if w <= 0:
            raise ValueError("Largura fixa deve ser > 0")
        self.w = w

    def spans(self, width: int) -> List[Tuple[int, int]]:
        x = 0
        out: List[Tuple[int, int]] = []
        while x < width:
            out.append((x, min(x + self.w, width)))
            x += self.w
        return out


# ============================ Job ============================

class ImageJob:
    def __init__(self, path: Path, conf: AppConfig) -> None:
        self.path = path
        self.conf = conf

    def run(self, strategy) -> List[Path]:
        if not self.path.exists():
            raise FileNotFoundError(f"Imagem não encontrada: {self.path}")

        with Image.open(self.path) as im:
            W, H = im.size
            logging.info(f"Imagem: {self.path.name} | {W}x{H}px | modo={im.mode}")

            out_dir = self._prepare_out_dir()
            spans = strategy.spans(W)
            digits = max(3, len(str(len(spans))))
            saved: List[Path] = []

            for i, (x0, x1) in enumerate(spans):
                crop = im.crop((x0, 0, x1, H))
                out_name = f"parte_{i:0{digits}d}.{self.conf.fmt}"
                out_path = out_dir / out_name
                kw = {"quality": 95} if self.conf.fmt in {"jpg", "jpeg"} else {}
                crop.save(out_path, **kw)
                saved.append(out_path)
                logging.info(f"Guardado: {out_path.name} [{x0}:{x1}] -> {x1-x0}px")

            logging.info(f"Total: {len(saved)} -> pasta: {out_dir}")
            return saved

    def _prepare_out_dir(self) -> Path:
        base = self.conf.output_dir
        if self.conf.run_subfolder:
            base = base / datetime.now().strftime("run_%Y%m%d_%H%M%S")
        final = base / self.path.stem
        if self.conf.clean_outputs and final.exists():
            shutil.rmtree(final, ignore_errors=True)
        final.mkdir(parents=True, exist_ok=True)
        return final


# ============================ Interativo ============================

class InteractiveSession:
    def __init__(self, conf: AppConfig) -> None:
        self.conf = conf

    def run(self) -> None:
        imgs = [p for p in self.conf.input_dir.iterdir()
                if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS]
        imgs.sort(key=lambda p: p.name.lower())

        if not imgs:
            logging.warning(f"Nenhuma imagem em {self.conf.input_dir}")
            print("Coloca imagens em 'entrada\\' e volta a correr.")
            return

        for img in imgs:
            with Image.open(img) as im:
                W, H = im.size

            choice = self.menu(img.name, W, H)
            if choice == "Q":
                logging.info("Terminado pelo utilizador.")
                break
            if choice == "S":
                logging.info(f"Saltado: {img.name}")
                continue

            if choice == "E":
                n = self.ask_int("Número de partes", 1, W, self.conf.num_parts)
                strategy = EqualPartsStrategy(n, self.conf.distribute_remainder)
            else:
                fw_default = self.conf.fixed_width or min(1040, W)
                fw = self.ask_int("Largura fixa (px)", 1, W, fw_default)
                strategy = FixedWidthStrategy(fw)

            job = ImageJob(img, self.conf)
            try:
                job.run(strategy)
            except Exception as ex:
                logging.exception(f"Erro ao processar {img.name}: {ex}")

    @staticmethod
    def menu(name: str, w: int, h: int) -> str:
        print(f"\nArquivo: {name} ({w}x{h}px)\n")
        print("[ E ] Partes iguais")
        print("[ F ] Largura fixa")
        print("[ S ] Saltar")
        print("[ Q ] Terminar\n")
        while True:
            raw = input("Escolhe opção [E]: ").strip().upper()
            if raw == "":
                return "E"
            if raw in {"E", "F", "S", "Q"}:
                return raw
            print("Inválido. Usa E, F, S ou Q.")

    @staticmethod
    def ask_int(msg: str, minv: int, maxv: int, default: int) -> int:
        while True:
            raw = input(f"{msg} [{default}]: ").strip()
            if raw == "":
                return default
            try:
                n = int(raw)
                if minv <= n <= maxv:
                    return n
            except ValueError:
                pass
            print(f"Inválido. Introduz inteiro entre {minv} e {maxv}.")


# ============================ CLI ============================

def parse_args():
    ap = argparse.ArgumentParser(description="Divide imagens em colunas iguais ou largura fixa (POO).")
    ap.add_argument("--image")
    ap.add_argument("--parts", type=int)
    ap.add_argument("--fixed", type=int)
    ap.add_argument("--non-interactive", action="store_true")
    ap.add_argument("--ini", default=INI_NAME)
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    conf = AppConfig.load_or_create(Path(args.ini))
    LogFactory.configure(conf.log_path)

    # modo não-interativo (uma imagem)
    if args.image and (args.parts or args.fixed):
        img = Path(args.image)
        if not img.exists():
            logging.error(f"Imagem não encontrada: {img}")
            return 2
        strategy = EqualPartsStrategy(args.parts, conf.distribute_remainder) if args.parts else FixedWidthStrategy(args.fixed)
        job = ImageJob(img, conf)
        try:
            job.run(strategy)
        except Exception as ex:
            logging.exception(f"Erro ao processar {img.name}: {ex}")
            return 1
        return 0

    # modo interativo (varre pasta)
    InteractiveSession(conf).run()
    return 0


if __name__ == "__main__":
    code = main()
    raise SystemExit(code)
