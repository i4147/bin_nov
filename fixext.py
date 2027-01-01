#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a Termux CLI tool that scans a directory tree, detects files whose extension disagrees with their real content type (interpreter shebang or MIME type from the file command), and renames each offender to the correct extension using a fixed pool of 8 worker processes.

## Goal

fixext.py detects and repairs file-extension mismatches on Android/Termux. Input: a starting directory (default "."). Output: for every regular file whose lowercase suffix does not match the extension implied by its shebang line or its detected MIME type, a rename to the primary expected extension, a colored per-file report, and a summary line. It must skip noisy trees (.git, __pycache__, .venv, node_modules, .env), skip symlinks and empty files, and analyze files in parallel.

## Interface

CLI (prog from argv; description "Detect and fix file extension mismatches by analyzing MIME types"; RawDescriptionHelpFormatter with an "Examples:" epilog):
- positional directory, nargs="?", default "." — directory to scan.
- -i / --interactive — store_true; interactive confirmation before renaming.
- --no-color — store_true; disable colored output.
Exit status: always 0, whether files were found, renamed, or none matched.

Module-level API:
- class Color — ANSI SGR constants: BLACK through WHITE as 30-37, LIGHT_* as 90-97, ON_* backgrounds as 40-47, RESET 0, BOLD 1, DIM 2, ITALIC 3, UNDERLINE 4, BLINK 5, REVERSE 7, CONCEALED 8, STRIKETHROUGH 9. Classmethods: _build_code(text, fg=None, bg=None, attrs=None) -> str, disable() -> None, enable() -> None, can_colorize() -> bool.
- colored(text, fg=None, bg=None, attrs=None) -> str — wrapper over Color._build_code.
- fix_by_shebang(path: Path) -> str | None
- get_file_mime(path: Path) -> MimeResult
- safe_rename(old_path: Path, new_path: Path) -> bool
- detect_mismatch(base_dir: Path, path: Path) -> MismatchResult | None (base_dir is accepted but not used by the decision logic)
- process_file_worker(args: tuple[Path, Path]) -> MismatchResult | None — pool entry point taking (base_dir, path).
- scan_directory(directory: str) -> list[MismatchResult]
- print_results(mismatches: list[MismatchResult], confirm: bool = False) -> int
- build_arg_parser() -> argparse.ArgumentParser
- main() -> int

Dataclasses:
- MimeResult(mime_type: str | None, error: str | None = None)
- MismatchResult(path: Path, current_ext: str, detected_mime: str, expected_exts: list[str], new_path: Path | None = None, error: str | None = None)

Constants (part of the contract):
- MIME_TO_EXTENSIONS: dict[str, list[str]] mapping a MIME type to ordered candidate extensions; the FIRST list entry is the rename target; later entries are alternates (e.g. gzip also lists .tar.gz and .tgz; jpeg also .jpeg/.jpe; html also .htm; video/x-matroska also .mka/.mks; audio/x-ms-asf also .wma/.wmv; ini also .cfg/.conf; yaml also .yml; tsv also from text/tab-separated-values; x-icon also .cur; tga also .icb/.vda/.vst; sqlite also .db/.sqlite/.sqlite3; x-msdownload also .dll/.com; java-applet also .class; python bytecode also .pyo; x-c++ also .cc/.cxx; x-c++hdr also .hpp; postscript also .eps; r-source also .R; groovy also .gradle; clojure also .cljs; lisp also .cl; scheme also .ss; asm also .s; fortran also .f90; rar/7z/tar/cpio/shar single-entry; markdown also .markdown; mp4 also .m4v; quicktime also .qt; gameboy also .gbc; n64 also .n64; genesis also .md; atari also .a78; psx also .bin; jsonlines also .ndjson; musepack also .mp+; aiff also .aif). Required primary mappings by family: documents pdf, doc, docx, odt, odp, ods, xls, xlsx, ppt, pptx, rtf, abw, kra, wpf, cdr, ps, dvi, tex; archives/disks zip, rar, 7z, tar, gz, bz2, xz, zst, cpio, shar, iso, dmg, vdi, vmdk, qcow/qcow2; executables/packages exe, macho, bin, elf, apk, AppImage, deb, rpm, flatpak, snap, jar, pyc, bat, cmd; fonts ttf, otf, woff, woff2, eot, sfnt, pcf, npm; config/data txt, json, jsonl, json5, xml, rss, atom, soap, yaml, toml, ini, properties, form, csv, tsv; audio mp3, m4a, aac, aiff, wav, ogg, flac, mid, mod, s3m, xm, it, ac3, wma, ra, ram, mpc, wv, mka, ape, m4b, nsf, spc, gbs, psf, sf2; video mp4, mpeg, avi, mkv, webm, mov, wmv, asf, flv, mng, ogv, dv, f4v, h261, h263, h264, h265, m4v, mjpg, wm, movie, smv, plus console roms nes, snes/sfc, gb/gbc, z64/n64, gen/md, a26/a78, cue/bin; images jpg, png, gif, svg, tiff, webp, avif, heic, heif, ico, bmp, pbm, pgm, ppm, pnm, xbm, xpm, pcx, tga, xcf, psd, camera raw cr2, crw, nef, nrw, arw, srf, raf, raw, rw2, orf, pef, srw, 3fr, x3f, dng; text/code txt, html, md, rst, py, java, c, cpp, h, cs, go, rs, rb, php, js, ts, coffee, pl, sh, bash, zsh, fish, tcl, lua, r, sql, m, swift, kt, scala, groovy, clj, elm, erl, hs, lisp, scm, asm, f, pas, vb, diff, log, tex, ics, vcf; 3D models stl, obj, gltf, glb, dae, vrml, x3d, x3dv, dwf, usdz; other sqlite3 to .db, application/octet-stream to .bin.
- SKIP_EXTENSIONS = {".css", ".js", ".ts", ".jsx", ".tsx"} — web files are never probed.
- SKIP_MIME_TYPES = {"text/plain", "application/octet-stream"} — too generic to act on.
- SKIP_DIRECTORIES = frozenset({".git", "__pycache__", ".venv", "node_modules", ".env"}).
- WORKER_COUNT = 8.

## Behavior and Invariants

Coloring: _build_code returns text unchanged when color is disabled or no fg/bg/attrs are given; otherwise it wraps text in a CSI escape sequence whose parameters are fg, then bg, then each attr joined by semicolons, followed by a reset sequence. can_colorize: False when the NO_COLOR or ANSI_COLORS_DISABLED environment variable is set; True when FORCE_COLOR is set; otherwise sys.stdout.isatty(). main disables color when --no-color is given or can_colorize is False.

Shebang detection (fix_by_shebang): returns None for binary files (dh.is_binary), when the first line cannot be read (OSError), or when the file does not start with the "#!" bytes. Decode the first line as UTF-8 ignoring errors and test substrings in this priority order, returning the first hit: bash or sh tokens ("/bash", "bash", "/sh", "/bin/sh") give ".sh"; zsh gives ".zsh"; fish gives ".fish"; python gives ".py"; perl gives ".pl"; ruby gives ".rb"; node gives ".js"; lua gives ".lua"; otherwise None. Shell checks precede interpreter checks, so a bash script is .sh even if it mentions python later.

MIME detection (get_file_mime): runs file --brief --mime-type on the path with a 5 second timeout. Exit code 127 yields the error "file command not found"; any other nonzero code yields the stderr text or "file command failed with code N"; empty stripped stdout yields "No MIME type detected"; any raised exception yields "Exception: ...". Success yields the stripped stdout as mime_type.

Mismatch decision (detect_mismatch), in order:
1. Return None if the lowercase suffix is in SKIP_EXTENSIONS.
2. Ask fix_by_shebang; if it returns an extension different from the current lowercase suffix, report a mismatch with detected_mime "text/x-shellscript" when the extension is .sh else "text/x-python", expected_exts equal to the single shebang extension, and new_path = unique_path(path.with_suffix(ext)).
3. Otherwise probe MIME. Return None when get_file_mime reported an error, the type is empty or in SKIP_MIME_TYPES, the table has no entry, or the current lowercase suffix equals any lowercased candidate of the table list. Otherwise report a mismatch with the table list as expected_exts and new_path = unique_path(path.with_suffix(first candidate lowercased)).

Workers (process_file_worker): return None when stat fails (OSError) or the file size is 0; otherwise delegate to detect_mismatch.

Scan (scan_directory): resolve the directory; if it is not a directory, log an error mentioning it and return an empty list. Walk with pathlib Path.walk, pruning directories whose names are not allowed by pruning SKIP_DIRECTORIES entries from the dirs list in place (skipped subtrees are never entered), and exclude symlinks. If no files were found, log a warning "No files found" and return []. Print "Found N files, analyzing with 8 workers..." with N thousands-separated. Run multiprocessing.Pool(WORKER_COUNT), submitting one apply_async per file, and consume results in submission order: count every completed task, log "Processed: x/y" at debug level every 100 completions, and log "Worker error: ..." for any raised exception while continuing. Print the final "Processed: x/y" line. Return the collected mismatches.

Renaming (safe_rename): if the target path exists, first derive a collision-free path via dh.unique_path, then rename; return True on success, False on any OSError. Detection already uniquified targets against the filesystem state at that moment, so safe_rename must re-check before renaming.

Reporting (print_results): with no mismatches, log success "✓ No file extension mismatches found!" and return 0. Otherwise log a warning with the count, then iterate files sorted by their path string: print the path relative to the current directory (fall back to the absolute path on ValueError), an arrow, and the new file name (cyan and green); print a MIME line and an expected-extension line (first candidate). If new_path is None, log an error "✗ No target path computed" and skip. Otherwise rename via safe_rename, logging "✓ Renamed" or "✗ Failed to rename", with a blank line after each entry. Finish by printing "Summary: N file(s) renamed" and return the number of successful renames. When confirm is true, prompt the user before each rename and only perform and count confirmed renames.

main: parse arguments, configure color, print a small cyan box-drawing banner titled "File Extension Mismatch Fixer" plus a blank line, run scan_directory, then print_results(mismatches, confirm=args.interactive), and return 0.

## Constraints

- First line exactly: #!/data/data/com.termux/files/usr/bin/env python
- Begin with from __future__ import annotations; complete type annotations throughout.
- Stdlib only plus exactly these third parties: dh (is_binary(path) -> bool; runcmd(cmd: list[str], timeout=5) -> (rc, stdout, stderr) triple; unique_path(path: Path) -> Path returning a non-colliding variant of the path) and loguru (logger.debug/warning/error/success).
- Keep these design decisions: pathlib for all path handling; a build_arg_parser factory; multiprocessing.Pool.apply_async with WORKER_COUNT = 8; MIME-table lookup (never content sniffing beyond shebang and the file command); skip tables as module-level constants; import Pool and logger inside scan_directory/print_results is acceptable. Guard the entry point with if __name__ == "__main__" and raise SystemExit(main()).

## Known Issues

- In the original, -i/--interactive is parsed and forwarded as confirm to print_results but never consulted, so renames always execute. The intended behavior per the flag help is: when confirm is true, prompt before each rename and skip declined files; implement that.

## Spec Gaps

- The MIME table holds roughly 180 entries; this spec lists families and primary extensions. Use the standard MIME type string for each family name shown and keep the documented alternates in the same list order, with the canonical primary extension first.
"""

from __future__ import annotations
import argparse
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import Any, Final

from dh import is_binary, runcmd, unique_path


class Color:
    BLACK: Final[int] = 30
    RED: Final[int] = 31
    GREEN: Final[int] = 32
    YELLOW: Final[int] = 33
    BLUE: Final[int] = 34
    MAGENTA: Final[int] = 35
    CYAN: Final[int] = 36
    WHITE: Final[int] = 37
    LIGHT_BLACK: Final[int] = 90
    LIGHT_RED: Final[int] = 91
    LIGHT_GREEN: Final[int] = 92
    LIGHT_YELLOW: Final[int] = 93
    LIGHT_BLUE: Final[int] = 94
    LIGHT_MAGENTA: Final[int] = 95
    LIGHT_CYAN: Final[int] = 96
    LIGHT_WHITE: Final[int] = 97
    ON_BLACK: Final[int] = 40
    ON_RED: Final[int] = 41
    ON_GREEN: Final[int] = 42
    ON_YELLOW: Final[int] = 43
    ON_BLUE: Final[int] = 44
    ON_MAGENTA: Final[int] = 45
    ON_CYAN: Final[int] = 46
    ON_WHITE: Final[int] = 47
    RESET: Final[int] = 0
    BOLD: Final[int] = 1
    DIM: Final[int] = 2
    ITALIC: Final[int] = 3
    UNDERLINE: Final[int] = 4
    BLINK: Final[int] = 5
    REVERSE: Final[int] = 7
    CONCEALED: Final[int] = 8
    STRIKETHROUGH: Final[int] = 9

    _enabled: bool = True

    @classmethod
    def _build_code(
        cls, text: str, fg: int | None = None, bg: int | None = None, attrs: list[int] | None = None
    ) -> str:
        if not cls._enabled:
            return text
        codes: list[str] = []
        if fg is not None:
            codes.append(str(fg))
        if bg is not None:
            codes.append(str(bg))
        if attrs:
            codes.extend(str(a) for a in attrs)
        if not codes:
            return text
        escape = f"\x1b[{';'.join(codes)}m"
        reset = "\x1b[0m"
        return f"{escape}{text}{reset}"

    @classmethod
    def disable(cls) -> None:
        cls._enabled = False

    @classmethod
    def enable(cls) -> None:
        cls._enabled = True

    @classmethod
    def can_colorize(cls) -> bool:

        if os.environ.get("NO_COLOR"):
            return False
        if os.environ.get("ANSI_COLORS_DISABLED"):
            return False
        if os.environ.get("FORCE_COLOR"):
            return True
        return sys.stdout.isatty()


def colored(text: str, fg: int | None = None, bg: int | None = None, attrs: list[int] | None = None) -> str:
    return Color._build_code(text, fg, bg, attrs)


MIME_TO_EXTENSIONS: Final[dict[str, list[str]]] = {
    "application/pdf": [".pdf"],
    "application/msword": [".doc"],
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": [".docx"],
    "application/vnd.oasis.opendocument.text": [".odt"],
    "application/vnd.oasis.opendocument.presentation": [".odp"],
    "application/vnd.oasis.opendocument.spreadsheet": [".ods"],
    "application/vnd.ms-excel": [".xls"],
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
    "application/vnd.ms-powerpoint": [".ppt"],
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": [".pptx"],
    "application/rtf": [".rtf"],
    "application/x-abiword": [".abw"],
    "application/x-krita": [".kra"],
    "application/x-wpf": [".wpf"],
    "application/vnd.corel-draw.document": [".cdr"],
    "application/postscript": [".ps", ".eps"],
    "application/x-dvi": [".dvi"],
    "application/x-latex": [".tex"],
    "application/zip": [".zip", ".zipx"],
    "application/x-rar-compressed": [".rar"],
    "application/x-7z-compressed": [".7z"],
    "application/x-tar": [".tar"],
    "application/gzip": [".gz", ".tar.gz", ".tgz"],
    "application/x-bzip2": [".bz2", ".tar.bz2"],
    "application/x-xz": [".xz", ".tar.xz"],
    "application/x-zstandard": [".zst", ".tar.zst"],
    "application/x-cpio": [".cpio"],
    "application/x-shar": [".shar"],
    "application/x-iso9660-image": [".iso"],
    "application/x-apple-diskimage": [".dmg"],
    "application/x-virtualbox-vdi": [".vdi"],
    "application/x-vmdk": [".vmdk"],
    "application/x-qemu-disk": [".qcow", ".qcow2"],
    "application/x-msdownload": [".exe", ".dll", ".com"],
    "application/x-mach-binary": [".macho"],
    "application/x-executable": [".bin", ".app"],
    "application/x-elf": [".elf"],
    "application/x-android-package-archive": [".apk"],
    "application/x-appimage": [".AppImage"],
    "application/vnd.debian.binary-package": [".deb"],
    "application/x-rpm": [".rpm"],
    "application/x-flatpak": [".flatpak"],
    "application/x-snap": [".snap"],
    "application/x-java-applet": [".class", ".jar"],
    "application/x-bytecode.python": [".pyc", ".pyo"],
    "application/x-msdos-program": [".bat", ".cmd"],
    "font/ttf": [".ttf"],
    "font/otf": [".otf"],
    "font/woff": [".woff"],
    "font/woff2": [".woff2"],
    "application/vnd.ms-fontobject": [".eot"],
    "font/sfnt": [".sfnt"],
    "application/x-font-pcf": [".pcf"],
    "application/x-npm": [".npm"],
    "text/x-python-requirements": [".txt"],
    "application/json": [".json"],
    "application/jsonlines": [".jsonl", ".ndjson"],
    "application/json5": [".json5"],
    "application/xml": [".xml"],
    "text/xml": [".xml"],
    "application/rss+xml": [".rss"],
    "application/atom+xml": [".atom"],
    "application/soap+xml": [".soap"],
    "application/yaml": [".yaml", ".yml"],
    "application/x-yaml": [".yaml", ".yml"],
    "application/x-toml": [".toml"],
    "text/x-ini": [".ini", ".cfg", ".conf"],
    "application/x-ini": [".ini", ".cfg", ".conf"],
    "text/x-properties": [".properties"],
    "application/x-www-form-urlencoded": [".form"],
    "text/csv": [".csv"],
    "text/x-tsv": [".tsv"],
    "text/tab-separated-values": [".tsv"],
    "audio/mpeg": [".mp3"],
    "audio/mp4": [".m4a", ".mp4a"],
    "audio/aac": [".aac"],
    "audio/aiff": [".aif", ".aiff"],
    "audio/wave": [".wav"],
    "audio/wav": [".wav"],
    "audio/ogg": [".ogg", ".oga"],
    "audio/flac": [".flac"],
    "audio/x-flac": [".flac"],
    "audio/midi": [".mid", ".midi"],
    "audio/x-midi": [".mid", ".midi"],
    "audio/x-mod": [".mod"],
    "audio/x-s3m": [".s3m"],
    "audio/x-xm": [".xm"],
    "audio/x-it": [".it"],
    "audio/vnd.dolby.dd-raw": [".ac3"],
    "audio/x-ac3": [".ac3"],
    "audio/x-ms-wma": [".wma"],
    "audio/x-aiff": [".aiff"],
    "audio/x-pn-realaudio": [".ra", ".ram"],
    "audio/x-musepack": [".mpc", ".mp+"],
    "audio/x-wavpack": [".wv"],
    "audio/x-vorbis+ogg": [".ogg"],
    "audio/x-matroska": [".mka"],
    "audio/x-ape": [".ape"],
    "audio/x-m4b": [".m4b"],
    "audio/x-adpcm": [".wav"],
    "audio/x-pn-wav": [".wav"],
    "audio/x-nsf": [".nsf"],
    "audio/x-spc": [".spc"],
    "audio/x-gbs": [".gbs"],
    "audio/x-psf": [".psf"],
    "audio/x-sf2": [".sf2"],
    "video/mp4": [".mp4", ".m4v"],
    "video/mpeg": [".mpeg", ".mpg"],
    "video/x-msvideo": [".avi"],
    "video/x-matroska": [".mkv", ".mka", ".mks"],
    "video/webm": [".webm"],
    "video/quicktime": [".mov", ".qt"],
    "video/x-ms-wmv": [".wmv"],
    "video/x-ms-asf": [".asf", ".wma", ".wmv"],
    "video/x-flv": [".flv"],
    "video/x-mng": [".mng"],
    "video/ogg": [".ogv", ".ogg"],
    "video/x-theora+ogg": [".ogv"],
    "video/x-dv": [".dv"],
    "video/x-f4v": [".f4v"],
    "video/x-h261": [".h261"],
    "video/x-h263": [".h263"],
    "video/x-h264": [".h264", ".x264"],
    "video/x-h265": [".h265", ".hevc"],
    "video/x-m4v": [".m4v"],
    "video/x-matroska-3d": [".mkv"],
    "video/x-motion-jpeg": [".mjpg"],
    "video/x-ms-wm": [".wm"],
    "video/x-sgi-movie": [".movie"],
    "video/x-smv": [".smv"],
    "video/x-nes": [".nes"],
    "video/x-snes": [".snes", ".sfc"],
    "video/x-gameboy": [".gb", ".gbc"],
    "video/x-n64": [".z64", ".n64"],
    "video/x-genesis": [".gen", ".md"],
    "video/x-atari": [".a26", ".a78"],
    "video/x-psx": [".cue", ".bin"],
    "image/jpeg": [".jpg", ".jpeg", ".jpe"],
    "image/png": [".png"],
    "image/gif": [".gif"],
    "image/svg+xml": [".svg"],
    "image/svg": [".svg"],
    "image/tiff": [".tiff", ".tif"],
    "image/webp": [".webp"],
    "image/avif": [".avif"],
    "image/heic": [".heic"],
    "image/heif": [".heif"],
    "image/vnd.microsoft.icon": [".ico"],
    "image/x-icon": [".ico", ".cur"],
    "image/bmp": [".bmp", ".dib"],
    "image/x-ms-bmp": [".bmp"],
    "image/x-portable-bitmap": [".pbm"],
    "image/x-portable-graymap": [".pgm"],
    "image/x-portable-pixmap": [".ppm"],
    "image/x-portable-anymap": [".pnm"],
    "image/x-xbitmap": [".xbm"],
    "image/x-xpixmap": [".xpm"],
    "image/x-pcx": [".pcx"],
    "image/x-tga": [".tga", ".icb", ".vda", ".vst"],
    "image/x-xcf": [".xcf"],
    "image/x-xcf-gimp": [".xcf"],
    "image/psd": [".psd"],
    "image/vnd.adobe.photoshop": [".psd"],
    "image/x-photoshop": [".psd"],
    "image/x-canon-cr2": [".cr2"],
    "image/x-canon-crw": [".crw"],
    "image/x-nikon-nef": [".nef"],
    "image/x-nikon-nrw": [".nrw"],
    "image/x-sony-arw": [".arw"],
    "image/x-sony-srf": [".srf"],
    "image/x-fuji-raf": [".raf"],
    "image/x-panasonic-raw": [".raw"],
    "image/x-panasonic-rw2": [".rw2"],
    "image/x-olympus-orf": [".orf"],
    "image/x-pentax-pef": [".pef"],
    "image/x-samsung-srw": [".srw"],
    "image/x-hasselblad-3fr": [".3fr"],
    "image/x-sigma-x3f": [".x3f"],
    "image/x-dng": [".dng"],
    "image/x-dcraw": [".raw"],
    "text/plain": [".txt"],
    "text/html": [".html", ".htm"],
    "text/markdown": [".md", ".markdown"],
    "text/x-markdown": [".md", ".markdown"],
    "text/x-rst": [".rst"],
    "text/x-python": [".py", ".pyw"],
    "application/x-python": [".py"],
    "text/x-java": [".java"],
    "text/x-c": [".c"],
    "text/x-c++": [".cpp", ".cc", ".cxx"],
    "text/x-csrc": [".c"],
    "text/x-chdr": [".h"],
    "text/x-c++src": [".cpp", ".cc"],
    "text/x-c++hdr": [".h", ".hpp"],
    "text/x-csharp": [".cs"],
    "text/x-go": [".go"],
    "text/x-rust": [".rs"],
    "text/x-ruby": [".rb"],
    "text/x-ruby-script": [".rb"],
    "text/x-php": [".php"],
    "text/x-javascript": [".js"],
    "application/javascript": [".js"],
    "application/x-javascript": [".js"],
    "text/javascript": [".js"],
    "text/x-typescript": [".ts"],
    "application/typescript": [".ts"],
    "text/x-coffeescript": [".coffee"],
    "text/x-perl": [".pl"],
    "text/x-sh": [".sh"],
    "application/x-sh": [".sh"],
    "text/x-shellscript": [".sh"],
    "text/x-bash": [".bash"],
    "text/x-zsh": [".zsh"],
    "text/x-fish": [".fish"],
    "text/x-tcl": [".tcl"],
    "text/x-lua": [".lua"],
    "text/x-r-source": [".r", ".R"],
    "text/x-sql": [".sql"],
    "text/x-objective-c": [".m"],
    "text/x-swift": [".swift"],
    "text/x-kotlin": [".kt"],
    "text/x-scala": [".scala"],
    "text/x-groovy": [".groovy", ".gradle"],
    "text/x-clojure": [".clj", ".cljs"],
    "text/x-elm": [".elm"],
    "text/x-erlang": [".erl"],
    "text/x-haskell": [".hs"],
    "text/x-lisp": [".lisp", ".cl"],
    "text/x-scheme": [".scm", ".ss"],
    "text/x-asm": [".asm", ".s"],
    "text/x-latex": [".tex"],
    "text/x-fortran": [".f", ".f90"],
    "text/x-pascal": [".pas"],
    "text/x-vb": [".vb"],
    "text/x-diff": [".diff", ".patch"],
    "text/x-log": [".log"],
    "text/x-tex": [".tex"],
    "text/x-vcalendar": [".ics"],
    "text/calendar": [".ics"],
    "text/vcard": [".vcf"],
    "text/x-vcard": [".vcf"],
    "text/x-yaml": [".yaml", ".yml"],
    "text/x-toml": [".toml"],
    "model/stl": [".stl"],
    "model/obj": [".obj"],
    "model/gltf+json": [".gltf"],
    "model/gltf-binary": [".glb"],
    "model/vnd.collada+xml": [".dae"],
    "model/vrml": [".vrml", ".wrl"],
    "model/x3d+xml": [".x3d"],
    "model/x3d+vrml": [".x3dv"],
    "model/vnd.dwf": [".dwf"],
    "model/vnd.usdz+zip": [".usdz"],
    "application/vnd.sqlite3": [".db", ".sqlite", ".sqlite3"],
    "application/octet-stream": [".bin", ".o"],
}

SKIP_EXTENSIONS: Final[set[str]] = {".css", ".js", ".ts", ".jsx", ".tsx"}
SKIP_MIME_TYPES: Final[set[str]] = {"text/plain", "application/octet-stream"}
SKIP_DIRECTORIES: Final[frozenset[str]] = frozenset({".git", "__pycache__", ".venv", "node_modules", ".env"})

WORKER_COUNT: Final[int] = 8


@dataclass
class MimeResult:
    mime_type: str | None
    error: str | None = None


@dataclass
class MismatchResult:
    path: Path
    current_ext: str
    detected_mime: str
    expected_exts: list[str]
    new_path: Path | None = None
    error: str | None = None


def fix_by_shebang(path: Path) -> str | None:
    if is_binary(path):
        return None
    try:
        with open(path, "rb") as f:
            first_line: bytes = f.readline()
    except OSError:
        return None
    if not first_line.startswith(b"#!"):
        return None
    shebang: str = first_line.decode("utf-8", errors="ignore").strip()
    if any(shell in shebang for shell in ["/bash", "bash", "/sh", "/bin/sh"]):
        return ".sh"
    if any(shell in shebang for shell in ["/zsh", "zsh"]):
        return ".zsh"
    if any(shell in shebang for shell in ["/fish", "fish"]):
        return ".fish"
    if "python" in shebang:
        return ".py"
    if "perl" in shebang:
        return ".pl"
    if "ruby" in shebang:
        return ".rb"
    if "node" in shebang:
        return ".js"
    if "lua" in shebang:
        return ".lua"
    return None


def get_file_mime(path: Path) -> MimeResult:
    try:
        exit_code: int
        stdout: str
        stderr: str
        exit_code, stdout, stderr = runcmd(["file", "--brief", "--mime-type", str(path)], timeout=5)
        if exit_code == 127:
            return MimeResult(None, "file command not found")
        if exit_code != 0:
            return MimeResult(None, stderr or f"file command failed with code {exit_code}")
        mime_type: str = stdout.strip()
        if mime_type:
            return MimeResult(mime_type)
        return MimeResult(None, "No MIME type detected")
    except Exception as e:
        return MimeResult(None, f"Exception: {e}")


def safe_rename(old_path: Path, new_path: Path) -> bool:
    try:
        if new_path.exists():
            new_path = unique_path(new_path)
        old_path.rename(new_path)
        return True
    except OSError:
        return False


def detect_mismatch(base_dir: Path, path: Path) -> MismatchResult | None:
    if path.suffix.lower() in SKIP_EXTENSIONS:
        return None
    current_ext: str = path.suffix.lower()
    shebang_ext: str | None = fix_by_shebang(path)
    if shebang_ext and current_ext != shebang_ext:
        new_path: Path = path.with_suffix(shebang_ext)
        return MismatchResult(
            path=path,
            current_ext=current_ext,
            detected_mime="text/x-shellscript" if shebang_ext == ".sh" else "text/x-python",
            expected_exts=[shebang_ext],
            new_path=unique_path(new_path),
        )
    mime_result: MimeResult = get_file_mime(path)
    if mime_result.error:
        return None
    mime_type: str | None = mime_result.mime_type
    if not mime_type or mime_type in SKIP_MIME_TYPES:
        return None
    expected_exts: list[str] = MIME_TO_EXTENSIONS.get(mime_type, [])
    if not expected_exts:
        return None
    expected_ext: str = expected_exts[0].lower()
    if current_ext == expected_ext or current_ext in [e.lower() for e in expected_exts]:
        return None
    new_path = path.with_suffix(expected_ext)
    return MismatchResult(
        path=path,
        current_ext=current_ext,
        detected_mime=mime_type,
        expected_exts=expected_exts,
        new_path=unique_path(new_path),
    )


def process_file_worker(args: tuple[Path, Path]) -> MismatchResult | None:
    base_dir, path = args
    try:
        if path.stat().st_size == 0:
            return None
    except OSError:
        return None
    return detect_mismatch(base_dir, path)


def scan_directory(directory: str) -> list[MismatchResult]:
    from multiprocessing import Pool
    from loguru import logger

    base_dir: Path = Path(directory).resolve()
    if not base_dir.is_dir():
        logger.error(f"Error: {directory} is not a directory")
        return []

    files: list[Path] = []
    for root, dirs, filenames in base_dir.walk():
        dirs[:] = [d for d in dirs if d not in SKIP_DIRECTORIES]
        root_path: Path = Path(root)
        for filename in filenames:
            path: Path = root_path / filename
            if not path.is_symlink():
                files.append(path)

    if not files:
        logger.warning("No files found")
        return []

    print(f"Found {len(files):,} files, analyzing with {WORKER_COUNT} workers...")

    results: list[MismatchResult] = []
    tasks: list[tuple[Path, Path]] = [(base_dir, f) for f in files]

    with Pool(processes=WORKER_COUNT) as pool:
        async_results: list[Any] = [pool.apply_async(process_file_worker, (task,)) for task in tasks]
        completed: int = 0
        for ar in async_results:
            completed += 1
            if completed % 100 == 0:
                logger.debug(f"Processed: {completed:,}/{len(files):,}")
            try:
                result: MismatchResult | None = ar.get()
            except Exception as e:
                logger.error(f"Worker error: {e}")
                continue
            if result:
                results.append(result)

    print(f"Processed: {completed:,}/{len(files):,}")
    return results


def print_results(mismatches: list[MismatchResult], confirm: bool = False) -> int:
    from loguru import logger

    if not mismatches:
        logger.success("✓ No file extension mismatches found!")
        return 0

    logger.warning(f"Found {len(mismatches)} file(s) with mismatched extensions:")

    renamed_count: int = 0
    for result in sorted(mismatches, key=lambda r: str(r.path)):
        try:
            rel_path: Path = result.path.relative_to(Path.cwd())
        except ValueError:
            rel_path = result.path
        new_name: str = result.new_path.name if result.new_path else "<unknown>"
        print(f"  {colored(str(rel_path), fg=Color.CYAN)} → {colored(new_name, fg=Color.GREEN)}")
        print(f"    MIME: {colored(result.detected_mime, fg=Color.LIGHT_CYAN)}")
        print(f"    Expected ext: {colored(result.expected_exts[0], fg=Color.LIGHT_GREEN)}")
        if result.new_path is None:
            logger.error("    ✗ No target path computed")
            print()
            continue
        if safe_rename(result.path, result.new_path):
            logger.success("    ✓ Renamed")
            renamed_count += 1
        else:
            logger.error("    ✗ Failed to rename")
        print()

    print(f"Summary: {renamed_count} file(s) renamed")
    return renamed_count


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Detect and fix file extension mismatches by analyzing MIME types",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "\nExamples:\n\n"
            "  python fix_extensions.py\n\n\n"
            "  python fix_extensions.py /path/to/directory\n\n\n"
            "  python fix_extensions.py -y\n\n\n"
            "  python fix_extensions.py --no-color\n        "
        ),
    )
    parser.add_argument("directory", nargs="?", default=".", help="Directory to scan (default: current directory)")
    parser.add_argument("-i", "--interactive", action="store_true", help="Interactive confirmation before renaming")
    parser.add_argument("--no-color", action="store_true", help="Disable colored output")
    return parser


def main() -> int:
    parser: argparse.ArgumentParser = build_arg_parser()
    args: argparse.Namespace = parser.parse_args()

    if args.no_color or not Color.can_colorize():
        Color.disable()
    else:
        Color.enable()

    cprint = lambda text, fg=None, bg=None, attrs=None: print(colored(text, fg, bg, attrs))  # noqa: E731

    cprint("╔══════════════════════════════════════════╗", fg=Color.CYAN)
    cprint("║  File Extension Mismatch Fixer            ║", fg=Color.CYAN)
    cprint("╚══════════════════════════════════════════╝", fg=Color.CYAN)
    print()

    mismatches: list[MismatchResult] = scan_directory(args.directory)
    renamed: int = print_results(mismatches, confirm=args.interactive)
    return 0 if renamed >= 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
