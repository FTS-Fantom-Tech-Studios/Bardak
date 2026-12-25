#!/usr/bin/env python3
"""Build a JSON file manifest for a game launcher (Python 3.8+)."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile


CHUNK_SIZE = 1024 * 1024
EXCLUDED_NAMES = {'.git', '.gitattributes'}


def raise_walk_error(error):
    raise error


def is_link(path):
    # isjunction is available on Windows in Python 3.12 and later.
    return path.is_symlink() or getattr(os.path, 'isjunction', lambda _: False)(path)


def hash_file(path):
    digest = hashlib.sha256()
    size = 0
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        for chunk in iter(lambda: stream.read(CHUNK_SIZE), b''):
            digest.update(chunk)
            size += len(chunk)
        after = os.fstat(stream.fileno())
    current = path.stat()
    def signature(info):
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns
    if signature(before) != signature(after) or signature(after) != signature(current) or size != after.st_size:
        raise OSError(f'Файл изменился во время чтения: {path}')
    return {'sha256': digest.hexdigest(), 'size': size}


def scan(root, output):
    script = Path(__file__).resolve()
    files = {}
    for directory, subdirs, names in os.walk(root, onerror=raise_walk_error, followlinks=False):
        folder = Path(directory)
        subdirs[:] = sorted(name for name in subdirs
                            if name.casefold() not in EXCLUDED_NAMES and not is_link(folder / name))
        for name in sorted(names):
            if name.casefold() in EXCLUDED_NAMES:
                continue
            path = folder / name
            if path == output or path == script or is_link(path):
                continue
            if not stat.S_ISREG(path.stat().st_mode):
                continue
            relative = path.relative_to(root).as_posix()
            files[relative] = hash_file(path)
    return dict(sorted(files.items()))


def write_manifest(output, manifest):
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n',
                                         dir=output.parent, prefix='.manifest-',
                                         suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(manifest, stream, ensure_ascii=False, allow_nan=False, indent=2)
            stream.write('\n')
        os.replace(temporary, output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description='Создаёт или обновляет JSON-манифест файлов игры с SHA-256.')
    parser.add_argument('root', type=Path, help='Папка с файлами игры')
    parser.add_argument('-o', '--output', type=Path, help='Путь к манифесту; по умолчанию manifest.json внутри папки игры')
    args = parser.parse_args()

    try:
        root = args.root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError(f'Ожидалась папка: {root}')
        output = args.output if args.output is not None else root / 'manifest.json'
        if is_link(output):
            raise ValueError(f'Манифест не должен быть ссылкой: {output}')
        output = output.resolve()
        if output == Path(__file__).resolve():
            raise ValueError('Путь к манифесту совпадает с путём к скрипту.')
        try:
            with output.open(encoding='utf-8-sig') as stream:
                manifest = json.load(stream)
        except FileNotFoundError:
            manifest = {'version': '1.0.0'}
        if not isinstance(manifest, dict) or 'version' not in manifest:
            raise ValueError('В существующем манифесте нужен JSON-объект с полем "version".')

        manifest['files'] = scan(root, output)
        write_manifest(output, manifest)
        print(f'Манифест обновлён: {output} ({len(manifest["files"])} файлов)')
        return 0
    except (OSError, ValueError, RuntimeError) as error:
        print(f'Ошибка: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
