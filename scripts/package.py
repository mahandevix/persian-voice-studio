"""Create the release ZIP from source files and the built frontend."""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SOURCE_FILES = {
    "backend": ("*.py", "requirements*.txt"),
    "frontend": ("index.html", "package.json", "package-lock.json", "tsconfig.json", "*.config.*"),
    "frontend/public": ("vajin-icon-*.png",),
    "frontend/src": ("*.tsx", "*.ts", "*.css", "fonts/*.ttf", "fonts/*.woff2", "fonts/*-OFL.txt"),
    "frontend/dist": ("index.html", "vajin-icon-*.png", "assets/*.js", "assets/*.css", "assets/*.ttf", "assets/*.woff2"),
    "scripts": ("*.py", "python-runtime.txt"),
    "tests": ("test_*.py",),
    "docs": ("*.md",),
    ".github": ("workflows/*.yml", "dependabot.yml"),
    ".": ("*.command", "*.bat", "README*.md", "SECURITY.md", "THIRD_PARTY_NOTICES.md", "LICENSE", ".gitignore"),
}


def files():
    for directory, patterns in SOURCE_FILES.items():
        for pattern in patterns:
            yield from (path for path in (ROOT / directory).glob(pattern)
                        if path.is_file() and not path.is_symlink())


def package(output):
    if not (ROOT / "frontend/dist/index.html").is_file():
        raise SystemExit("Build the production frontend first.")
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(set(files())):
            name = "vajin/" + path.relative_to(ROOT).as_posix()
            member = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = (0o100755 if path.suffix == ".command" else 0o100644) << 16
            archive.writestr(member, path.read_bytes(), compress_type=ZIP_DEFLATED)
    print(f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {output.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    package(parser.parse_args().output)
