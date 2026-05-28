import argparse
import asyncio
import json
import logging
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Dict, Any, List

from PIL import Image
from chrome_lens_py import LensAPI

from lenskuro.converter import generate_mokuro_volume


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png", ".webp", ".avif")
ARCHIVE_SUFFIXES = (".cbz", ".zip")
TEMP_DIRECTORY_PREFIX = "lenskuro_"


def _get_volume_name(volume: Path) -> str:
    return volume.stem if volume.is_file() else volume.name


def _is_supported_archive(file: Path) -> bool:
    return file.is_file() and file.suffix.lower() in ARCHIVE_SUFFIXES


async def _process_image(api: LensAPI, image_path: Path, language: str) -> Dict[str, Any]:
    """Process a single image with chrome-lens-py."""
    with Image.open(image_path) as img:
        img_rgb = img.convert('RGB')
        img_width, img_height = img_rgb.size
        
        result = await api.process_image(
            image_path=img_rgb,
            ocr_language=language,
            output_format='lines',
        )
        
        return {
            'json_data': result,
            'filename': image_path.name,
            'img_width': img_width,
            'img_height': img_height
        }


async def _process_directory(api: LensAPI, volume_path: Path, language: str) -> List[Dict[str, Any]]:
    """Process all images in a directory."""
    results: List[Dict[str, Any]] = []
    
    for p in sorted(volume_path.iterdir()):
        if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES:
            log.info(f"  Processing: {p.name}")
            try:
                result = await _process_image(api, p, language)
                results.append(result)
            except Exception as e:
                log.error(f"    Error processing {p.name}: {e}")
                raise
    
    return results


async def _process_file(api: LensAPI, volume_path: Path, language: str) -> List[Dict[str, Any]]:
    """Process images in a CBZ/ZIP file."""
    with tempfile.TemporaryDirectory(prefix=TEMP_DIRECTORY_PREFIX) as temp_dir:
        temp_path = Path(temp_dir)
        with zipfile.ZipFile(volume_path) as f:
            for entry in f.infolist():
                f.extract(entry, temp_path)
        
        return await _process_directory(api, temp_path, language)


async def run_async(args):
    """Main async function."""
    volume_paths: List[Path] = []
    metadata: Dict[str, Any] = {}
    
    if args.volume:
        volume_paths.append(args.volume)
        metadata['title'] = _get_volume_name(args.volume)
        metadata['title_uuid'] = uuid.uuid4()
        metadata['parent_dir'] = args.volume.parent
    elif args.parent_dir:
        seen_volume_names: set[str] = set()
        
        for p in sorted(args.parent_dir.iterdir()):
            if not p.is_dir() and not _is_supported_archive(p):
                continue
            
            volume_name = _get_volume_name(p)
            if volume_name in seen_volume_names:
                log.warning(f"Skipping duplicate volume: {p}")
                continue
            
            volume_paths.append(p)
            seen_volume_names.add(volume_name)
        
        metadata['title'] = args.parent_dir.name
        metadata['title_uuid'] = uuid.uuid4()
        metadata['parent_dir'] = args.parent_dir
    
    log.info(f"Processing {len(volume_paths)} volume(s) for '{metadata['title']}'")
    log.info(f"OCR language: {args.language}")
    
    api = LensAPI()
    
    for volume_path in volume_paths:
        volume_name = _get_volume_name(volume_path)
        log.info(f"Starting volume: {volume_name}")
        
        lens_json_pages: List[Dict[str, Any]] = []
        try:
            if volume_path.is_dir():
                lens_json_pages = await _process_directory(api, volume_path, args.language)
            elif _is_supported_archive(volume_path):
                lens_json_pages = await _process_file(api, volume_path, args.language)
            else:
                log.warning(f"Skipping unsupported volume: {volume_path}")
                continue
        except Exception as e:
            if args.ignore_errors:
                log.error(f"Error processing volume {volume_name}: {e}")
                continue
            else:
                raise
        
        output_mokuro_path = volume_path.parent / f"{volume_name}.mokuro"
        
        mokuro_data = generate_mokuro_volume(
            title=metadata['title'],
            title_uuid=str(metadata['title_uuid']),
            volume_name=volume_name,
            volume_json_data=lens_json_pages,
        )
        
        with open(output_mokuro_path, 'w', encoding='utf-8') as f:
            json.dump(mokuro_data, f, ensure_ascii=False, indent=2)
        
        log.info(f"Generated {output_mokuro_path.name}")
    
    log.info("All volumes successfully generated.")


def run():
    parser = argparse.ArgumentParser(description="Generate mokuro files using Google Lens via chrome-lens-py")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "volume",
        nargs="?",
        type=Path,
        help="Path to a single volume (directory or CBZ/ZIP file)",
    )
    group.add_argument(
        "--parent_dir",
        type=Path,
        help="Path to manga title directory containing multiple volumes",
    )
    parser.add_argument(
        "--language",
        type=str,
        default="auto",
        help="OCR language code (e.g., 'ja', 'th', 'en', 'auto' for auto-detect)",
    )
    parser.add_argument(
        "--ignore_errors",
        action="store_true",
        help="Continue processing volumes even if an error occurs",
    )
    args = parser.parse_args()
    
    asyncio.run(run_async(args))


if __name__ == "__main__":
    run()
