"""Compile the manuscript and appendix from LaTeX and combine into one PDF.

Requires pdflatex (system package) and pypdf (requirements-paper.txt).
The default output is in tmp/; use --write-paper to refresh the tracked PDF.
"""
import argparse
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PAPER = ROOT / 'paper'


def compile_pdf(filename, output):
    if not shutil.which('pdflatex'):
        raise SystemExit('pdflatex is required; install a TeX distribution to build the paper.')
    command = ['pdflatex', '-halt-on-error', '-interaction=nonstopmode',
               f'-output-directory={output}', filename]
    for _ in range(2):
        proc = subprocess.run(command, cwd=PAPER, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True)
        if proc.returncode:
            print(proc.stdout[-4500:])
            raise SystemExit(f'LaTeX build failed for {filename}')
    artifact = output / filename.replace('.tex', '.pdf')
    if not artifact.is_file():
        raise SystemExit(f'Expected PDF missing: {artifact}')
    return artifact


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'tmp/paper_build')
    parser.add_argument('--write-paper', action='store_true', help='Replace tracked paper/research_paper.pdf')
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    main_pdf = compile_pdf('manuscript.tex', output)
    appendix_pdf = compile_pdf('appendix.tex', output)
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError as exc:
        raise SystemExit('Install paper build dependency: pip install -r requirements-paper.txt') from exc
    writer = PdfWriter()
    writer.append(str(main_pdf)); writer.append(str(appendix_pdf))
    combined = output / 'research_paper.pdf'
    with combined.open('wb') as out:
        writer.write(out)
    print(f'Combined paper: {combined} ({len(PdfReader(str(combined)).pages)} pages)')
    if args.write_paper:
        shutil.copy2(combined, PAPER / 'research_paper.pdf')
        print('Updated paper/research_paper.pdf')


if __name__ == '__main__':
    main()
