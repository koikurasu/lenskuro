import argparse
import asyncio
import json
import logging
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Dict, Any, List

import httpx
from PIL import Image, UnidentifiedImageError
from chrome_lens_py import LensAPI
from chrome_lens_py.exceptions import LensAPIError

from lenskuro.converter import generate_mokuro_volume


logging.basicConfig(
    level=logging.WARNING,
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
        # Skip OCR for images smaller than 50px in either dimension
        if img_width < 50 or img_height < 50:
            raise UnidentifiedImageError(f"Image {image_path.name} is too small ({img_width}x{img_height}) for OCR")
        
        max_retries = 8
        base_delay = 2.0
        for attempt in range(1, max_retries + 1):
            try:
                result = await api.process_image(
                    image_path=img_rgb,
                    ocr_language=language,
                    output_format='lines',
                )
                break
            except (LensAPIError, httpx.HTTPError) as e:
                if attempt == max_retries:
                    log.error(f"Failed to process image {image_path.name} after {max_retries} attempts.")
                    raise
                
                delay = base_delay * (2 ** (attempt - 1))
                log.warning(
                    f"Transient error processing {image_path.name} (attempt {attempt}/{max_retries}): {e}. "
                    f"Retrying in {delay:.1f}s..."
                )
                await asyncio.sleep(delay)
        
        return {
            'json_data': result,
            'filename': image_path.name,
            'img_width': img_width,
            'img_height': img_height
        }


async def _process_directory(api: LensAPI, volume_path: Path, language: str, volume_name: str = None, verbose: bool = False) -> List[Dict[str, Any]]:
    """Process all images in a directory."""
    results: List[Dict[str, Any]] = []
    
    images = [
        p for p in sorted(volume_path.iterdir())
        if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES
        and not p.name.startswith("._")
        and "__MACOSX" not in p.parts
    ]
    if not images:
        return results
    
    if verbose:
        for p in images:
            log.info(f"  Processing: {p.name}")
            try:
                result = await _process_image(api, p, language)
                results.append(result)
            except (UnidentifiedImageError, OSError) as e:
                log.warning(f"  Skipping invalid/corrupt image {p.name}: {e}")
                continue
            except Exception as e:
                log.error(f"    Error processing {p.name}: {e}")
                raise
    else:
        from tqdm import tqdm
        desc = f"Processing {volume_name}" if volume_name else "Processing"
        for p in tqdm(images, desc=desc, unit="img", leave=False):
            try:
                result = await _process_image(api, p, language)
                results.append(result)
            except (UnidentifiedImageError, OSError) as e:
                log.warning(f"Skipping invalid/corrupt image {p.name}: {e}")
                continue
            except Exception as e:
                log.error(f"    Error processing {p.name}: {e}")
                raise
    
    return results


async def _process_file(api: LensAPI, volume_path: Path, language: str, volume_name: str = None, verbose: bool = False) -> List[Dict[str, Any]]:
    """Process images in a CBZ/ZIP file."""
    with tempfile.TemporaryDirectory(prefix=TEMP_DIRECTORY_PREFIX) as temp_dir:
        temp_path = Path(temp_dir)
        with zipfile.ZipFile(volume_path) as f:
            for entry in f.infolist():
                f.extract(entry, temp_path)
        
        return await _process_directory(api, temp_path, language, volume_name=volume_name, verbose=verbose)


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
    
    if args.verbose:
        log.info(f"Processing {len(volume_paths)} volume(s) for '{metadata['title']}'")
        log.info(f"OCR language: {args.language}")
    else:
        print(f"Processing {len(volume_paths)} volume(s) for '{metadata['title']}' (OCR language: {args.language})")
    
    api = LensAPI()
    
    if not args.verbose:
        from tqdm.contrib.logging import logging_redirect_tqdm
        context = logging_redirect_tqdm()
    else:
        import contextlib
        context = contextlib.nullcontext()
        
    with context:
        if not args.verbose and len(volume_paths) > 1:
            from tqdm import tqdm
            volume_iterator = tqdm(volume_paths, desc="Overall Progress", unit="vol")
        else:
            volume_iterator = volume_paths
            
        for volume_path in volume_iterator:
            volume_name = _get_volume_name(volume_path)
            # Skip processing if the mokuro file already exists
            output_mokuro_path = volume_path.parent / f"{volume_name}.mokuro"
            if output_mokuro_path.exists():
                if args.verbose:
                    log.info(f"Skipping {output_mokuro_path.name} – already exists")
                else:
                    print(f"Skipping {output_mokuro_path.name} – already exists")
                continue
            if args.verbose:
                log.info(f"Starting volume: {volume_name}")
            if output_mokuro_path.exists():
                if args.verbose:
                    log.info(f"Skipping {output_mokuro_path.name} – already exists")
                else:
                    print(f"Skipping {output_mokuro_path.name} – already exists")
                continue

            lens_json_pages: List[Dict[str, Any]] = []
            try:
                if volume_path.is_dir():
                    lens_json_pages = await _process_directory(
                        api, volume_path, args.language, volume_name=volume_name, verbose=args.verbose
                    )
                elif _is_supported_archive(volume_path):
                    lens_json_pages = await _process_file(
                        api, volume_path, args.language, volume_name=volume_name, verbose=args.verbose
                    )
                else:
                    log.warning(f"Skipping unsupported volume: {volume_path}")
                    continue
            except Exception as e:
                if args.ignore_errors:
                    log.error(f"Error processing volume {volume_name}: {e}")
                    continue
                else:
                    raise
            
            mokuro_data = generate_mokuro_volume(
                title=metadata['title'],
                title_uuid=str(metadata['title_uuid']),
                volume_name=volume_name,
                volume_json_data=lens_json_pages,
            )

            with open(output_mokuro_path, 'w', encoding='utf-8') as f:
                json.dump(mokuro_data, f, ensure_ascii=False, indent=2)

            if args.verbose:
                log.info(f"Generated {output_mokuro_path.name}")
        
    if args.verbose:
        log.info("All volumes successfully generated.")
    else:
        print("All volumes successfully generated.")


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
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Print verbose logging output, including Google Lens API calls",
    )
    args = parser.parse_args()
    
    log_level = logging.INFO if args.verbose else logging.WARNING
    logging.getLogger().setLevel(log_level)
    
    if not args.verbose:
        for logger_name in ["chrome_lens_py", "httpx", "httpcore"]:
            logging.getLogger(logger_name).setLevel(logging.WARNING)
            
    asyncio.run(run_async(args))


if __name__ == "__main__":
    run()
