"""Issue #23: wyeksportuj gotowa sesje do ZIP (CSV i JSON, bez nagrania obrazu).

Przyklad: python laptop/export_session.py laptop/sessions/2026-11-28_23-15-00
"""
from __future__ import annotations

import argparse
from pathlib import Path
import zipfile


def export_session(folder: str | Path, destination: str | Path | None = None) -> Path:
    source = Path(folder)
    if not (source.is_dir() and (source / 'metadata.json').is_file()):
        raise ValueError(f'Niepoprawny katalog sesji: {source}')
    if not (source / 'summary.json').is_file():
        raise ValueError('Sesja nie jest zakonczona: brak summary.json')
    output = Path(destination) if destination else source.parent / f'{source.name}.zip'
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.resolve().is_relative_to(source.resolve()):
        raise ValueError('Archiwum ZIP nie moze znajdowac sie wewnatrz sesji')
    files = sorted(p for p in source.iterdir() if p.is_file() and p.suffix in ('.csv', '.json'))
    with zipfile.ZipFile(output, mode='w', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6) as archive:
        for path in files:
            archive.write(path, arcname=f'{source.name}/{path.name}')
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session_dir', help='Katalog zakonczonej sesji')
    parser.add_argument('--out', default=None, help='Sciezka pliku ZIP')
    args = parser.parse_args()
    try:
        output = export_session(args.session_dir, args.out)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f'[EXPORT] Zapisano {output}')


if __name__ == '__main__':
    main()
