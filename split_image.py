# -*- coding: utf-8 -*-
"""
SplitImage (POO, versão melhorada):
- Varre 'entrada/' e, por imagem, mostra menu:
  [E] Partes iguais | [F] Largura fixa | [V] Vertical | [P] Preview | [S] Saltar | [Q] Terminar
- Linha de comandos para 1 imagem: --image --parts/--fixed/--vertical
- INI auto-gerado/atualizado com templates e validações
- Logs detalhados em consola e logs/run_split.log
- Sistema de undo, batch mode, sobreposição
"""

from __future__ import annotations
import argparse
import configparser
import logging
import time
import json
import shutil
from logging.handlers import RotatingFileHandler
from pathlib import Path
from datetime import datetime
from typing import List, Tuple, Optional, Union, Protocol, Dict, Any
from dataclasses import dataclass
from enum import Enum

try:
    from PIL import Image
    from tqdm import tqdm
except ImportError as e:
    print(f"Falta dependência: {e.name}. Corre o run.bat para instalar.")
    raise SystemExit(1)

APP_NAME = "split_image"
INI_NAME = "split_image.ini"
SUPPORTED_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}


# ============================ Types & Enums ============================

class SplitDirection(Enum):
    HORIZONTAL = "horizontal"
    VERTICAL = "vertical"


@dataclass
class SplitResult:
    """Resultado de uma operação de divisão"""
    image_path: Path
    output_dir: Path
    parts: List[Path]
    strategy_used: str
    elapsed_time: float
    total_size_mb: float


class SplitStrategy(Protocol):
    """Protocol para estratégias de divisão"""
    def spans(self, width: int, height: int, direction: SplitDirection) -> List[Tuple[int, int, int, int]]:
        """Retorna lista de (x0, y0, x1, y1) para cada parte"""
        ...
    
    def get_description(self) -> str:
        """Descrição da estratégia para logs"""
        ...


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
        self.quality = 95
        self.clean_outputs = False
        self.run_subfolder = False
        self.output_template = "{image_name}"  # Novo: template para pastas
        self.fixed_width: Optional[int] = None
        self.overlap_px = 0  # Novo: sobreposição entre partes
        self.min_part_size = 10  # Novo: tamanho mínimo de parte
        self.max_memory_mb = 500  # Novo: limite de memória
        self.batch_mode = False  # Novo: modo batch
        self.preview_mode = False  # Novo: modo preview
        self.enable_undo = True  # Novo: sistema de undo
        self.log_path = Path("logs") / "run_split.log"
        self.undo_path = Path("logs") / "undo_history.json"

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
        c.quality = max(1, min(100, int(g("quality", c.quality))))
        
        c.clean_outputs = g("clean_outputs", "false").lower() in {"1", "true", "yes", "sim"}
        c.run_subfolder = g("run_subfolder", "false").lower() in {"1", "true", "yes", "sim"}
        c.output_template = g("output_template", c.output_template)
        
        fw = g("fixed_width", "").strip()
        c.fixed_width = int(fw) if fw.isdigit() and int(fw) > 0 else None
        
        c.overlap_px = max(0, int(g("overlap_px", c.overlap_px)))
        c.min_part_size = max(1, int(g("min_part_size", c.min_part_size)))
        c.max_memory_mb = max(50, int(g("max_memory_mb", c.max_memory_mb)))
        c.batch_mode = g("batch_mode", "false").lower() in {"1", "true", "yes", "sim"}
        c.preview_mode = g("preview_mode", "false").lower() in {"1", "true", "yes", "sim"}
        c.enable_undo = g("enable_undo", "true").lower() in {"1", "true", "yes", "sim"}
        
        c.log_path = Path(g("log_path", c.log_path))
        c.undo_path = Path(g("undo_path", c.undo_path))

        # Validar e criar pastas
        c._validate_and_setup()
        return c

    def _validate_and_setup(self) -> None:
        """Validar configurações e criar pastas necessárias"""
        # Validações
        if self.fixed_width and self.fixed_width <= 0:
            logging.warning(f"fixed_width inválido ({self.fixed_width}), ignorando")
            self.fixed_width = None
        
        if self.quality < 1 or self.quality > 100:
            logging.warning(f"quality inválida ({self.quality}), usando 95")
            self.quality = 95
        
        if "{image_name}" not in self.output_template:
            logging.warning("output_template sem {image_name}, adicionando")
            self.output_template = f"{self.output_template}_{'{image_name}'}"
        
        # Criar pastas
        for path in [self.input_dir, self.output_dir, self.log_path.parent, self.undo_path.parent]:
            path.mkdir(parents=True, exist_ok=True)
        
        # Verificar pasta de entrada
        if not self.input_dir.exists():
            logging.warning(f"Pasta de entrada não existe: {self.input_dir}")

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
            "quality": str(c.quality),
            "clean_outputs": str(c.clean_outputs).lower(),
            "run_subfolder": str(c.run_subfolder).lower(),
            "output_template": c.output_template,
            "fixed_width": "" if c.fixed_width is None else str(c.fixed_width),
            "overlap_px": str(c.overlap_px),
            "min_part_size": str(c.min_part_size),
            "max_memory_mb": str(c.max_memory_mb),
            "batch_mode": str(c.batch_mode).lower(),
            "preview_mode": str(c.preview_mode).lower(),
            "enable_undo": str(c.enable_undo).lower(),
            "log_path": str(c.log_path),
            "undo_path": str(c.undo_path),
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

        fh = RotatingFileHandler(str(log_path), maxBytes=1_024_000, backupCount=5, encoding="utf-8")
        fh.setFormatter(fmt)
        root.addHandler(fh)


# ============================ Estratégias ============================

class EqualPartsStrategy:
    def __init__(self, n: int, distribute: bool = True, overlap: int = 0) -> None:
        if n <= 0:
            raise ValueError("Número de partes deve ser >= 1")
        self.n = n
        self.distribute = distribute
        self.overlap = max(0, overlap)

    def spans(self, width: int, height: int, direction: SplitDirection) -> List[Tuple[int, int, int, int]]:
        if width <= 0 or height <= 0:
            raise ValueError(f"Dimensões inválidas: {width}x{height}")
        
        size = width if direction == SplitDirection.HORIZONTAL else height
        
        if self.n > size:
            logging.warning(f"Número de partes ({self.n}) > dimensão ({size}), ajustando")
            actual_n = min(self.n, size)
        else:
            actual_n = self.n
        
        base = size // actual_n
        resto = size % actual_n
        pos = 0
        out: List[Tuple[int, int, int, int]] = []
        
        for i in range(actual_n):
            part_size = base + (1 if self.distribute and i < resto else 0)
            
            if direction == SplitDirection.HORIZONTAL:
                end_pos = min(pos + part_size + self.overlap, width) if i < actual_n - 1 else width
                out.append((pos, 0, end_pos, height))
            else:
                end_pos = min(pos + part_size + self.overlap, height) if i < actual_n - 1 else height
                out.append((0, pos, width, end_pos))
            
            pos += part_size
        
        return out

    def get_description(self) -> str:
        return f"{self.n} partes iguais (distribuir={self.distribute}, overlap={self.overlap}px)"


class FixedSizeStrategy:
    def __init__(self, size: int, overlap: int = 0) -> None:
        if size <= 0:
            raise ValueError("Tamanho fixo deve ser > 0")
        self.size = size
        self.overlap = max(0, overlap)

    def spans(self, width: int, height: int, direction: SplitDirection) -> List[Tuple[int, int, int, int]]:
        if width <= 0 or height <= 0:
            raise ValueError(f"Dimensões inválidas: {width}x{height}")
        
        total_size = width if direction == SplitDirection.HORIZONTAL else height
        pos = 0
        out: List[Tuple[int, int, int, int]] = []
        
        while pos < total_size:
            if direction == SplitDirection.HORIZONTAL:
                end_pos = min(pos + self.size, width)
                out.append((pos, 0, end_pos, height))
                pos += self.size - self.overlap
            else:
                end_pos = min(pos + self.size, height)
                out.append((0, pos, width, end_pos))
                pos += self.size - self.overlap
            
            if pos >= total_size or end_pos == total_size:
                break
        
        return out

    def get_description(self) -> str:
        return f"Tamanho fixo {self.size}px (overlap={self.overlap}px)"


# ============================ Undo System ============================

class UndoManager:
    def __init__(self, undo_path: Path) -> None:
        self.undo_path = undo_path
        self.max_history = 10

    def save_operation(self, result: SplitResult) -> None:
        """Salvar operação no histórico de undo"""
        try:
            history = self._load_history()
            
            operation = {
                "timestamp": datetime.now().isoformat(),
                "image_path": str(result.image_path),
                "output_dir": str(result.output_dir),
                "parts": [str(p) for p in result.parts],
                "strategy": result.strategy_used,
                "elapsed_time": result.elapsed_time,
                "total_size_mb": result.total_size_mb
            }
            
            history.append(operation)
            
            # Manter apenas as últimas operações
            if len(history) > self.max_history:
                history = history[-self.max_history:]
            
            with self.undo_path.open("w", encoding="utf-8") as f:
                json.dump(history, f, indent=2, ensure_ascii=False)
                
        except Exception as e:
            logging.warning(f"Erro ao salvar undo: {e}")

    def get_last_operation(self) -> Optional[Dict[str, Any]]:
        """Obter última operação"""
        try:
            history = self._load_history()
            return history[-1] if history else None
        except Exception as e:
            logging.warning(f"Erro ao ler histórico undo: {e}")
            return None

    def undo_last_operation(self) -> bool:
        """Desfazer última operação"""
        try:
            history = self._load_history()
            if not history:
                return False
            
            last_op = history.pop()
            
            # Remover arquivos criados
            output_dir = Path(last_op["output_dir"])
            if output_dir.exists():
                shutil.rmtree(output_dir, ignore_errors=True)
                logging.info(f"Undo: Removida pasta {output_dir}")
            
            # Salvar histórico atualizado
            with self.undo_path.open("w", encoding="utf-8") as f:
                json.dump(history, f, indent=2, ensure_ascii=False)
            
            return True
            
        except Exception as e:
            logging.error(f"Erro durante undo: {e}")
            return False

    def _load_history(self) -> List[Dict[str, Any]]:
        """Carregar histórico"""
        if not self.undo_path.exists():
            return []
        
        try:
            with self.undo_path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return []


# ============================ Job ============================

class ImageJob:
    def __init__(self, path: Path, conf: AppConfig) -> None:
        self.path = path
        self.conf = conf
        self.undo_manager = UndoManager(conf.undo_path) if conf.enable_undo else None

    def run(self, strategy: SplitStrategy, direction: SplitDirection = SplitDirection.HORIZONTAL, 
            preview_only: bool = False) -> Optional[SplitResult]:
        """Executar job de divisão"""
        if not self.path.exists():
            raise FileNotFoundError(f"Imagem não encontrada: {self.path}")

        start_time = time.time()
        
        try:
            with Image.open(self.path) as im:
                W, H = im.size
                mode = im.mode
                
                # Verificar tamanho vs memória
                estimated_mb = (W * H * len(mode)) / (1024 * 1024)
                if estimated_mb > self.conf.max_memory_mb:
                    logging.warning(f"Imagem grande ({estimated_mb:.1f}MB), pode usar muita memória")
                
                logging.info(f"Imagem: {self.path.name} | {W}x{H}px | modo={mode} | ~{estimated_mb:.1f}MB")
                
                spans = strategy.spans(W, H, direction)
                
                # Filtrar partes muito pequenas
                valid_spans = []
                for span in spans:
                    x0, y0, x1, y1 = span
                    if (x1 - x0) >= self.conf.min_part_size and (y1 - y0) >= self.conf.min_part_size:
                        valid_spans.append(span)
                    else:
                        logging.warning(f"Parte muito pequena ignorada: {x1-x0}x{y1-y0}px")
                
                if not valid_spans:
                    logging.error("Nenhuma parte válida gerada")
                    return None
                
                if preview_only:
                    return self._create_preview_result(valid_spans, strategy, start_time)
                
                return self._process_spans(im, valid_spans, strategy, start_time)
                
        except (Image.UnidentifiedImageError, OSError) as e:
            logging.error(f"Erro ao abrir imagem {self.path.name}: {e}")
            raise
        except MemoryError:
            logging.error(f"Imagem muito grande para processar: {self.path.name}")
            raise
        except Exception as e:
            logging.exception(f"Erro inesperado ao processar {self.path.name}: {e}")
            raise

    def _create_preview_result(self, spans: List[Tuple[int, int, int, int]], 
                             strategy: SplitStrategy, start_time: float) -> SplitResult:
        """Criar resultado de preview"""
        elapsed = time.time() - start_time
        
        print(f"\n=== PREVIEW ===")
        print(f"Estratégia: {strategy.get_description()}")
        print(f"Total de partes: {len(spans)}")
        
        for i, (x0, y0, x1, y1) in enumerate(spans):
            print(f"  Parte {i+1:03d}: [{x0},{y0}] -> [{x1},{y1}] = {x1-x0}x{y1-y0}px")
        
        return SplitResult(
            image_path=self.path,
            output_dir=Path("preview"),
            parts=[],
            strategy_used=strategy.get_description(),
            elapsed_time=elapsed,
            total_size_mb=0.0
        )

    def _process_spans(self, im: Image.Image, spans: List[Tuple[int, int, int, int]], 
                      strategy: SplitStrategy, start_time: float) -> SplitResult:
        """Processar spans e salvar partes"""
        out_dir = self._prepare_out_dir()
        digits = max(3, len(str(len(spans))))
        saved: List[Path] = []
        total_size = 0
        
        # Usar tqdm se disponível
        iterator = tqdm(enumerate(spans), total=len(spans), desc="Processando") if len(spans) > 1 else enumerate(spans)
        
        for i, (x0, y0, x1, y1) in iterator:
            try:
                crop = im.crop((x0, y0, x1, y1))
                out_name = f"parte_{i+1:0{digits}d}.{self.conf.fmt}"
                out_path = out_dir / out_name
                
                # Parâmetros de salvamento
                save_kwargs = {}
                if self.conf.fmt.lower() in {"jpg", "jpeg"}:
                    save_kwargs["quality"] = self.conf.quality
                    save_kwargs["optimize"] = True
                elif self.conf.fmt.lower() == "png":
                    save_kwargs["optimize"] = True
                
                crop.save(out_path, **save_kwargs)
                
                # Calcular tamanho
                size_mb = out_path.stat().st_size / (1024 * 1024)
                total_size += size_mb
                
                saved.append(out_path)
                logging.info(f"Guardado: {out_path.name} [{x0},{y0}]->[{x1},{y1}] = {x1-x0}x{y1-y0}px ({size_mb:.2f}MB)")
                
            except Exception as e:
                logging.error(f"Erro ao salvar parte {i+1}: {e}")
                continue
        
        elapsed = time.time() - start_time
        
        if saved:
            logging.info(f"Processamento concluído: {len(saved)} partes em {elapsed:.2f}s ({total_size:.2f}MB total)")
            logging.info(f"Pasta de saída: {out_dir}")
            
            result = SplitResult(
                image_path=self.path,
                output_dir=out_dir,
                parts=saved,
                strategy_used=strategy.get_description(),
                elapsed_time=elapsed,
                total_size_mb=total_size
            )
            
            # Salvar para undo
            if self.undo_manager:
                self.undo_manager.save_operation(result)
            
            return result
        else:
            logging.warning("Nenhuma parte foi salva com sucesso")
            return None

    def _prepare_out_dir(self) -> Path:
        """Preparar diretório de saída"""
        template_vars = {
            "date": datetime.now().strftime("%Y%m%d"),
            "time": datetime.now().strftime("%H%M%S"),
            "datetime": datetime.now().strftime("%Y%m%d_%H%M%S"),
            "image_name": self.path.stem
        }
        
        try:
            folder_name = self.conf.output_template.format(**template_vars)
        except KeyError as e:
            logging.warning(f"Template inválido, usando padrão: {e}")
            folder_name = self.path.stem
        
        base = self.conf.output_dir
        if self.conf.run_subfolder:
            base = base / datetime.now().strftime("run_%Y%m%d_%H%M%S")
        
        final = base / folder_name
        
        # Verificar espaço em disco (estimativa)
        if final.parent.exists():
            stat = shutil.disk_usage(final.parent)
            free_mb = stat.free / (1024 * 1024)
            if free_mb < 100:  # Menos de 100MB livres
                logging.warning(f"Pouco espaço em disco: {free_mb:.1f}MB livres")
        
        if self.conf.clean_outputs and final.exists():
            logging.info(f"Limpando pasta existente: {final}")
            shutil.rmtree(final, ignore_errors=True)
        
        final.mkdir(parents=True, exist_ok=True)
        return final


# ============================ Interativo ============================

class InteractiveSession:
    def __init__(self, conf: AppConfig) -> None:
        self.conf = conf
        self.undo_manager = UndoManager(conf.undo_path) if conf.enable_undo else None
        self.batch_settings: Optional[Dict[str, Any]] = None

    def run(self) -> None:
        imgs = self._get_image_list()
        if not imgs:
            logging.warning(f"Nenhuma imagem em {self.conf.input_dir}")
            print("Coloca imagens em 'entrada\\' e volta a correr.")
            return

        print(f"\nEncontradas {len(imgs)} imagens")
        
        # Verificar se há operação de undo disponível
        if self.undo_manager:
            last_op = self.undo_manager.get_last_operation()
            if last_op and self._ask_undo(last_op):
                return

        # Perguntar por batch mode se não configurado
        if not self.conf.batch_mode:
            use_batch = input("\nUsar modo batch (mesmas configurações para todas)? [s/N]: ").strip().lower()
            if use_batch in {"s", "sim", "y", "yes"}:
                self.conf.batch_mode = True

        for i, img in enumerate(imgs, 1):
            print(f"\n{'='*50}")
            print(f"Imagem {i}/{len(imgs)}")
            
            choice = self._process_image(img)
            if choice == "Q":
                logging.info("Terminado pelo utilizador.")
                break
            elif choice == "BATCH_STOP":
                break

    def _get_image_list(self) -> List[Path]:
        """Obter lista de imagens suportadas"""
        imgs = []
        for p in self.conf.input_dir.iterdir():
            if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS:
                imgs.append(p)
        return sorted(imgs, key=lambda p: p.name.lower())

    def _ask_undo(self, last_op: Dict[str, Any]) -> bool:
        """Perguntar se quer fazer undo"""
        dt = datetime.fromisoformat(last_op["timestamp"])
        print(f"\nÚltima operação: {last_op['strategy']} em {Path(last_op['image_path']).name}")
        print(f"Data: {dt.strftime('%d/%m/%Y %H:%M:%S')}")
        print(f"Partes criadas: {len(last_op['parts'])}")
        
        if input("Desfazer última operação? [s/N]: ").strip().lower() in {"s", "sim", "y", "yes"}:
            if self.undo_manager.undo_last_operation():
                print("Operação desfeita com sucesso!")
            else:
                print("Erro ao desfazer operação.")
            return True
        return False

    def _process_image(self, img: Path) -> str:
        """Processar uma imagem"""
        try:
            with Image.open(img) as im:
                W, H = im.size

            if self.conf.batch_mode and self.batch_settings:
                return self._process_batch(img, W, H)
            else:
                return self._process_interactive(img, W, H)

        except Exception as e:
            logging.exception(f"Erro ao processar {img.name}: {e}")
            return "S"  # Skip

    def _process_batch(self, img: Path, w: int, h: int) -> str:
        """Processar imagem em modo batch"""
        print(f"Arquivo: {img.name} ({w}x{h}px) [BATCH MODE]")
        
        try:
            job = ImageJob(img, self.conf)
            result = job.run(self.batch_settings["strategy"], self.batch_settings["direction"])
            if result:
                print(f"✓ Processado: {len(result.parts)} partes em {result.elapsed_time:.2f}s")
            else:
                print("✗ Erro no processamento")
        except Exception as e:
            logging.error(f"Erro batch em {img.name}: {e}")
            print("✗ Erro no processamento")
        
        return "CONTINUE"

    def _process_interactive(self, img: Path, w: int, h: int) -> str:
        """Processar imagem em modo interativo"""
        choice = self.menu(img.name, w, h)
        
        if choice in {"Q", "S"}:
            return choice
        
        direction = SplitDirection.HORIZONTAL
        strategy = None
        
        if choice == "E":
            n = self.ask_int("Número de partes", 1, max(w, h), self.conf.num_parts)
            if input("Incluir sobreposição? [s/N]: ").strip().lower() in {"s", "sim"}:
                overlap = self.ask_int("Pixels de sobreposição", 0, min(w//n, h//n)//2, self.conf.overlap_px)
            else:
                overlap = 0
            strategy = EqualPartsStrategy(n, self.conf.distribute_remainder, overlap)
            
        elif choice == "F":
            fw_default = self.conf.fixed_width or min(1040, w)
            fw = self.ask_int("Largura fixa (px)", self.conf.min_part_size, w, fw_default)
            if input("Incluir sobreposição? [s/N]: ").strip().lower() in {"s", "sim"}:
                overlap = self.ask_int("Pixels de sobreposição", 0, fw//2, self.conf.overlap_px)
            else:
                overlap = 0
            strategy = FixedSizeStrategy(fw, overlap)
            
        elif choice == "V":
            print("Divisão vertical:")
            print("1. Partes iguais")
            print("2. Altura fixa")
            v_choice = input("Escolha [1]: ").strip() or "1"
            
            direction = SplitDirection.VERTICAL
            if v_choice == "1":
                n = self.ask_int("Número de partes", 1, h, self.conf.num_parts)
                if input("Incluir sobreposição? [s/N]: ").strip().lower() in {"s", "sim"}:
                    overlap = self.ask_int("Pixels de sobreposição", 0, min(w//n, h//n)//2, self.conf.overlap_px)
                else:
                    overlap = 0
                strategy = EqualPartsStrategy(n, self.conf.distribute_remainder, overlap)
            else:
                fh_default = min(1040, h)
                fh = self.ask_int("Altura fixa (px)", self.conf.min_part_size, h, fh_default)
                if input("Incluir sobreposição? [s/N]: ").strip().lower() in {"s", "sim"}:
                    overlap = self.ask_int("Pixels de sobreposição", 0, fh//2, self.conf.overlap_px)
                else:
                    overlap = 0
                strategy = FixedSizeStrategy(fh, overlap)
                
        elif choice == "P":
            # Preview mode
            temp_strategy = self._get_preview_strategy(w, h)
            if temp_strategy:
                job = ImageJob(img, self.conf)
                job.run(temp_strategy[0], temp_strategy[1], preview_only=True)
            return self._process_interactive(img, w, h)  # Voltar ao menu

        if strategy:
            # Configurar batch se solicitado
            if self.conf.batch_mode and not self.batch_settings:
                if input("Aplicar estas configurações a todas as imagens? [S/n]: ").strip().lower() not in {"n", "no", "não"}:
                    self.batch_settings = {
                        "strategy": strategy,
                        "direction": direction
                    }
                    print("Modo batch ativado!")

            # Executar processamento
            try:
                job = ImageJob(img, self.conf)
                preview = self.conf.preview_mode or input("Fazer preview primeiro? [s/N]: ").strip().lower() in {"s", "sim"}
                
                if preview:
                    job.run(strategy, direction, preview_only=True)
                    if input("Continuar com o processamento? [S/n]: ").strip().lower() in {"n", "no", "não"}:
                        return "S"
                
                result = job.run(strategy, direction)
                if result:
                    print(f"✓ Sucesso: {len(result.parts)} partes, {result.elapsed_time:.2f}s, {result.total_size_mb:.2f}MB")
                else:
                    print("✗ Erro no processamento")
                    
            except KeyboardInterrupt:
                print("\nInterrompido pelo utilizador")
                return "Q"
            except Exception as e:
                logging.exception(f"Erro ao processar {img.name}: {e}")
                print(f"✗ Erro: {e}")

        return "CONTINUE"

    def _get_preview_strategy(self, w: int, h: int) -> Optional[Tuple[SplitStrategy, SplitDirection]]:
        """Obter estratégia para preview"""
        print("\n=== PREVIEW ===")
        print("1. Partes iguais horizontal")
        print("2. Largura fixa horizontal") 
        print("3. Partes iguais vertical")
        print("4. Altura fixa vertical")
        
        choice = input("Escolha [1]: ").strip() or "1"
        
        if choice == "1":
            n = self.ask_int("Número de partes", 1, w, min(5, w//100))
            return EqualPartsStrategy(n), SplitDirection.HORIZONTAL
        elif choice == "2":
            fw = self.ask_int("Largura fixa (px)", 50, w, min(1040, w//2))
            return FixedSizeStrategy(fw), SplitDirection.HORIZONTAL
        elif choice == "3":
            n = self.ask_int("Número de partes", 1, h, min(5, h//100))
            return EqualPartsStrategy(n), SplitDirection.VERTICAL
        elif choice == "4":
            fh = self.ask_int("Altura fixa (px)", 50, h, min(1040, h//2))
            return FixedSizeStrategy(fh), SplitDirection.VERTICAL
        
        return None

    def menu(self, name: str, w: int, h: int) -> str:
        """Menu principal"""
        # Estimativas úteis
        default_width = min(1040, w)
        estimated_parts_h = (w + default_width - 1) // default_width
        default_height = min(1040, h) 
        estimated_parts_v = (h + default_height - 1) // default_height
        
        print(f"\nArquivo: {name} ({w}x{h}px)")
        if self.batch_settings:
            print("[MODO BATCH ATIVO]")
        print(f"Largura fixa {default_width}px → ~{estimated_parts_h} partes horizontais")
        print(f"Altura fixa {default_height}px → ~{estimated_parts_v} partes verticais\n")
        
        print("[ E ] Partes iguais horizontais")
        print("[ F ] Largura fixa horizontal")
        print("[ V ] Divisão vertical")
        print("[ P ] Preview (testar configurações)")
        if self.undo_manager:
            print("[ U ] Desfazer última operação")
        print("[ S ] Saltar")
        print("[ Q ] Terminar")
        if self.batch_settings:
            print("[ B ] Sair do modo batch")
        print()
        
        while True:
            raw = input("Escolhe opção [E]: ").strip().upper()
            if raw == "":
                return "E"
            if raw in {"E", "F", "V", "P", "S", "Q"}:
                return raw
            if raw == "U" and self.undo_manager:
                last_op = self.undo_manager.get_last_operation()
                if last_op and self._ask_undo(last_op):
                    continue
                else:
                    print("Nenhuma operação para desfazer")
                    continue
            if raw == "B" and self.batch_settings:
                self.batch_settings = None
                self.conf.batch_mode = False
                print("Modo batch desativado")
                return self.menu(name, w, h)
            
            print("Inválido. Usa E, F, V, P, S, Q" + (", U" if self.undo_manager else "") + (", B" if self.batch_settings else ""))

    @staticmethod
    def ask_int(msg: str, minv: int, maxv: int, default: int) -> int:
        """Perguntar por inteiro com validação"""
        # Validar default
        if not (minv <= default <= maxv):
            logging.warning(f"Default {default} fora do range [{minv}, {maxv}], ajustando")
            default = max(minv, min(maxv, default))
        
        while True:
            raw = input(f"{msg} (entre {minv}-{maxv}) [{default}]: ").strip()
            if raw == "":
                return default
            try:
                n = int(raw)
                if minv <= n <= maxv:
                    return n
                else:
                    print(f"Valor fora do range. Usa entre {minv} e {maxv}.")
            except ValueError:
                print("Não é um número válido.")


# ============================ CLI ============================

def parse_args():
    ap = argparse.ArgumentParser(description="Divide imagens em colunas iguais ou largura fixa (POO melhorado).")
    ap.add_argument("--image", help="Caminho para imagem específica")
    ap.add_argument("--parts", type=int, help="Número de partes iguais")
    ap.add_argument("--fixed", type=int, help="Largura fixa em pixels")
    ap.add_argument("--vertical", action="store_true", help="Divisão vertical em vez de horizontal")
    ap.add_argument("--overlap", type=int, default=0, help="Pixels de sobreposição entre partes")
    ap.add_argument("--preview", action="store_true", help="Apenas mostrar preview sem salvar")
    ap.add_argument("--batch", action="store_true", help="Forçar modo batch")
    ap.add_argument("--ini", default=INI_NAME, help="Arquivo de configuração")
    ap.add_argument("--undo", action="store_true", help="Desfazer última operação")
    return ap.parse_args()


def main() -> int:
    args = parse_args()
    
    try:
        conf = AppConfig.load_or_create(Path(args.ini))
        LogFactory.configure(conf.log_path)
        
        # Undo via linha de comando
        if args.undo:
            if conf.enable_undo:
                undo_manager = UndoManager(conf.undo_path)
                last_op = undo_manager.get_last_operation()
                if last_op:
                    print(f"Desfazendo: {last_op['strategy']} em {Path(last_op['image_path']).name}")
                    if undo_manager.undo_last_operation():
                        print("✓ Operação desfeita com sucesso!")
                        return 0
                    else:
                        print("✗ Erro ao desfazer operação")
                        return 1
                else:
                    print("Nenhuma operação para desfazer")
                    return 0
            else:
                print("Sistema de undo desativado na configuração")
                return 1

        # Sobrescrever configurações via argumentos
        if args.batch:
            conf.batch_mode = True
        if args.preview:
            conf.preview_mode = True

        # Modo não-interativo (uma imagem)
        if args.image and (args.parts or args.fixed):
            img = Path(args.image)
            if not img.exists():
                logging.error(f"Imagem não encontrada: {img}")
                return 2
            
            direction = SplitDirection.VERTICAL if args.vertical else SplitDirection.HORIZONTAL
            
            if args.parts:
                strategy = EqualPartsStrategy(args.parts, conf.distribute_remainder, args.overlap)
            else:
                strategy = FixedSizeStrategy(args.fixed, args.overlap)
            
            job = ImageJob(img, conf)
            try:
                result = job.run(strategy, direction, preview_only=args.preview)
                if result and not args.preview:
                    print(f"✓ Sucesso: {len(result.parts)} partes, {result.elapsed_time:.2f}s")
                elif args.preview:
                    print("✓ Preview concluído")
                return 0
            except Exception as e:
                logging.exception(f"Erro ao processar {img.name}: {e}")
                return 1

        # Modo interativo (varre pasta)
        session = InteractiveSession(conf)
        session.run()
        return 0
        
    except KeyboardInterrupt:
        logging.info("Interrompido pelo utilizador")
        print("\nInterrompido pelo utilizador")
        return 130
    except Exception as e:
        logging.exception(f"Erro fatal: {e}")
        print(f"Erro fatal: {e}")
        return 1


if __name__ == "__main__":
    import sys
    sys.exit(main())