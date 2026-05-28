# lenskuro

Generate [mokuro](https://github.com/kha-white/mokuro) files using Google Lens via [chrome-lens-py](https://github.com/bropines/chrome-lens-py). Inspired by [owokuro](https://github.com/kamperemu/owokuro).

## Features

- Direct Google Lens OCR integration via chrome-lens-py
- Supports any language that Google Lens supports
- Generates standard .mokuro files compatible with [mokuro web reader](https://reader.mokuro.app/)
- Processes directories, CBZ files, and ZIP files

## Installation

```bash
pip install chrome-lens-py pillow
```

Then run the script directly:

```bash
python -m lenskuro.run /path/to/manga/vol1
```

Or install as a package:

```bash
pip install -e /path/to/lenskuro
lenskuro /path/to/manga/vol1
```

## Usage

### Process a single volume

```bash
python -m lenskuro.run /path/to/manga/vol1
```

This will generate `/path/to/manga/vol1.mokuro`.

### Process multiple volumes

If your directory structure looks like this:

```
manga/
├─vol1/
├─vol2/
├─vol3/
└─vol4/
```

Process all volumes:

```bash
python -m lenskuro.run --parent_dir /path/to/manga
```

### Specify OCR language

```bash
python -m lenskuro.run /path/to/manga/vol1 --language ja
```

BCP 47 language codes are supported.

### Continue on errors

```bash
python -m lenskuro.run --parent_dir /path/to/manga --ignore_errors
```

## Supported Formats

Volumes can be one of the following formats:

- Directory of images
- CBZ file
- ZIP file

Supported image formats: .jpg, .jpeg, .png, .webp, .avif

Images should be at the top level of the volume (nested folders are skipped).

## License

MIT
