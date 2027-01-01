#!/data/data/com.termux/files/usr/bin/env python

"""PROMPT: Implement nvim_plugin_tools.py, a Termux CLI with three subcommands: folderize organizes .lua files into per-plugin folders by detected plugin references, lock generates a lazy-lock.json from installed lazy.nvim plugin git repos, and split breaks a Lua plugin-spec table into one file per plugin.

## Goal

Single-file Neovim helper for Android/Termux. It only manipulates files; it never launches Neovim. folderize scans the current directory tree for .lua files, classifies each against a large plugin-pattern table, previews a per-plugin folder plan, and after an interactive yes/no prompt moves files into folders named after the plugins they reference, with leftovers going to an unclassified folder. lock walks the lazy.nvim plugin directory (default ~/.local/share/nvim/lazy), reads each plugin repo's git branch and HEAD commit, and writes a JSON lock file (default ~/.config/nvim/lazy-lock.json). split reads a Lua spec file or stdin, extracts every top-level brace block of the outermost table, and writes one short-named .lua file per plugin into an output directory, with optional luac/lua syntax validation and name normalization. Exit codes: folderize always 0 (including empty scans and declined prompts); lock 0 or 1; split 0 on success, 1 on input or parse errors. Warnings and errors go to stderr; status lines with emoji markers (folder, check, cross, warning glyphs) go to stdout.

## Interface

All functions are module-level; from __future__ import annotations is required.

- rglob(root, pattern="*", skip_dirs=None) -> list[Path]: recursive fnmatch glob built on os.scandir; never follows symlinks; prunes skip_dirs names; patterns containing a slash delegate to Path.rglob; unreadable directories are skipped silently.
- _unique_path(path: Path) -> Path: returns path if unused, else the first parent/stem_Nsuffix (N from 1) that is free.
- find_plugin_refs(path: Path, patterns: dict[str, list[str]] = PLUGIN_PATTERNS) -> set[str]: plugin names for which any pattern matches the UTF-8 file text or the lowercase basename, all case-insensitive; unreadable files print an error to stderr and yield an empty set.
- _safe_move(src: Path, dest_dir: Path) -> Path: creates dest_dir, resolves name conflicts by renaming to stem_Nsuffix (printing a conflict notice), moves with shutil.move, returns the final path.
- cmd_folderize(args: argparse.Namespace) -> int.
- _git_info(repo: Path) -> tuple[Optional[str], Optional[str]]: HEAD sha and abbreviated branch via git rev-parse run with cwd=repo and stderr suppressed; (None, None) on failure.
- cmd_lock_main(args: argparse.Namespace) -> int.
- _find_block(text: str, start: int) -> Optional[tuple[int, int]]: span of the brace-balanced block opening at start, quote- and escape-aware; None when text[start] is not an opening brace or the block never closes.
- _split_top_level(body: str) -> list[str]: the top-level brace blocks of a table body; commas separate entries only outside any brackets and outside quoted strings; non-brace segments are consumed and discarded.
- _extract_plugin_url(block: str) -> Optional[str]: first quoted string containing a slash (double-quoted, then single-quoted, then bracket-wrapped variants), falling back to a bare owner/repo identifier; None when nothing matches.
- _format_plugin_block(block: str) -> str: strips each line and rejoins; text already starting with return is kept; text starting with an opening brace gets a return prefix; anything else is wrapped as return followed by the body indented two spaces inside braces on their own lines.
- _balanced_braces(code: str) -> bool: quote- and escape-aware bracket matcher; False when unbalanced or a string remains open.
- _lua_syntax_valid(code: str) -> bool: luac -p - on stdin with a 5 second timeout, else lua -e with the code wrapped in an immediately-invoked function (5 second timeout), else the brace checker; missing interpreters and timeouts fall through to the next tier.
- cmd_split(args: argparse.Namespace) -> int.
- build_parser() -> argparse.ArgumentParser; main(argv: Optional[Sequence[str]] = None) -> int dispatches the subcommand and returns int(result), 0 when None.

Constants:
- _RGLIB_SKIP_DIRS: 23-name set: .git, .hg, .svn, __pycache__, .mypy_cache, .pytest_cache, .ruff_cache, .tox, .nox, .venv, venv, env, .env, node_modules, site-packages, dist, build, target, .idea, .vscode, .cache, __pypackages__, .gradle.
- PLUGIN_PATTERNS: dict[str, list[str]] with one to four case-insensitive regexes per plugin (require calls, setup calls, bare-name mentions). Required keys, grouped: managers lazy.nvim, packer.nvim, vim-plug; core UI telescope, fzf-lua, treesitter, lualine, bufferline, statuscol, indent-blankline, mini.nvim, noice, notify, dressing, dashboard, alpha, which-key, legendary; completion and LSP nvim-cmp, lspconfig, mason, mason-lspconfig, mason-tool-installer, null-ls, none-ls, conform, efm-langserver, fidget, lsp-status, lsp-signature, lsp-lines, goto-preview, lspsaga, lsp-ui; snippets luasnip, snippy, ultisnips, friendly-snippets; git gitsigns, neogit, vim-fugitive, git-blame, gitlinker, diffview, octo, git-conflict; explorers neo-tree, nvim-tree, oil, chad-tree; motion harpoon, hop, leap, flash, easymotion, marks, grapple, arrow; editing surround, autopairs, comment, ts-comments, tcomment, vim-commentary, dial, substitute, ultimate-autopair, vim-visual-multi, vim-illuminate, todo-comments, twilight, zen-mode, true-zen, colorizer, highlight-colors, vim-hexokinase; debug dap, dap-ui, dap-python, dap-go, nvim-dap-virtual-text, neotest, vim-test; support plenary; terminals toggleterm, floaterm, FTerm; sessions auto-session, persistence, project, telescope-project; panels trouble, spectre, nvim-bqf, vim-ripgrep, tagbar, vista, symbols-outline, aerial; database vim-dadbod, dadbod-ui, sqlite; languages vim-go, rust-tools, rustaceanvim plus a vim-<language> key for python, javascript, vue, react, markdown, tex, julia, r, scala, ruby, elixir, clojure, haskell, lua, rust, crystal, nim, zig, dart, flutter, kotlin, swift, solidity, php, perl, raku; misc undo-tree, whichkey, vim-repeat, vim-surround, vim-unimpaired, vim-abolish, vim-speeddating, vim-exchange, vim-characterize, vim-textobj, nvim-treesitter-textobjects, splitjoin, vim-sort, vim-easy-align, tabular, vim-argwrap, prettier, eslint, stylelint, ale, vim-lint, nvim-web-devicons, lspkind, vim-devicons, nerd-fonts; colorschemes tokyonight, catppuccin, onedark, gruvbox, nord, rose-pine, kanagawa, github-theme, dracula, everforest, material, nightfox, ayu, solarized, melange, vim-colorschemes; startup impatient, vim-startuptime, profile, vim-which-key, keys, cheatsheet, vim-help; tmux and windows vim-tmux, tmux-navigator, vim-tmux-navigator, window-picker, winshift, vim-maximizer, focus; scrolling scrollbar, nvim-scrollview, smoothscroll, neoscroll, vim-smoothie; remote and session files vim-remote, netrw, vim-ssh, vim-scp, vim-obsession, vim-startify, vim-projectionist, vim-dispatch, vim-eunuch, vim-rails.
- RENAME_MAP: exactly 14 entries: nvim-lspconfig to lsp, nvim-treesitter to treesitter, nvim-cmp to cmp, nvim-lint to lint, nvim-dap to dap, nvim-dap-ui to dap-ui, nvim-dap-virtual-text to dap-virtual-text, nvim-dap-python to dap-python, nvim-surround to surround, nvim-autopairs to autopairs, nvim-colorizer to colorizer, nvim-notify to notify, nvim-bqf to bqf, nvim-illuminate to illuminate.
- _URL_PATTERNS: 4-tuple of regexes matching double-quoted, single-quoted, and bracket-wrapped quoted strings that contain a slash.

CLI: prog "nvim_plugin_toolbox.py"; description "Unified Neovim plugin helper (folderize / lock / split)."; required subparsers, dest command.
- folderize: -d/--dry-run, store_true, previews without moving.
- lock: -l/--lazy-dir default ~/.local/share/nvim/lazy; -O/--output default ~/.config/nvim/lazy-lock.json.
- split: positional input, nargs "?", default "-" (file path or stdin); -o/--output directory, default "." for strict and "plugins" for simple; -e/--engine choices strict, simple, default strict; -v/--validate (store_true on dest validate) and -n/--no-validate (store_false); -r/--rename-map and -N/--no-rename-map (dest rename_map); -s/--sanitize and -S/--no-sanitize (dest sanitize); the three toggle pairs default to None and resolve per engine; -m/--move, -k/--keep-input, -D/--delete-input, all store_true.

## Behavior & Invariants

folderize: collect *.lua under cwd with rglob; zero files gives a notice and rc 0. Print per-file detection lines (paths relative to cwd, comma-joined sorted plugin names, or "No plugins detected"), then the plan grouped per plugin folder (sorted by name) plus unclassified. --dry-run stops there. Otherwise prompt "Proceed with moving files? (y/N): "; only y or yes proceeds, anything else cancels with rc 0. Moves run per plugin in first-seen order, then unclassified; each move is independent (failures print a cross line and continue); the final line reports the moved count; rc 0. A file matching several plugins is planned for every matching folder.

lock: expanduser both paths; a missing lazy dir prints an error plus a failure banner and returns 1; create the output parent. Iterate sorted entries, skipping non-directories and directories without a .git entry (skip lines printed). For each repo run git rev-parse HEAD and git rev-parse --abbrev-ref HEAD; failures exclude the plugin (cross line). Success prints a check line with the first 8 commit characters and the branch. Write a JSON object mapping plugin name to an object with branch and commit keys, indented 2, plus a trailing newline, using a plain open and write (not atomic); an OSError writing prints an error and returns 1. Print totals, rc 0.

split:
1. Input "-" reads stdin; a TTY stdin is an error, rc 1. A missing file is an error, rc 1. The output directory (explicit, else "." for strict or "plugins" for simple) is created with parents before parsing.
2. Find the outermost table: index of the first "return" occurrence (0 when absent), then the first opening brace at or after it; none gives "No table found in file", rc 1. _find_block extracts the balanced span; unbalanced gives "Unbalanced braces in file", rc 1. The inner text is split into top-level blocks.
3. Skip blank blocks and bare empty-brace blocks. Blocks with no extractable URL print a stderr warning with a 100-character preview and are skipped.
4. Short name = last URL path segment minus a trailing .nvim; the rename map applies when enabled; when sanitizing, every character outside alphanumerics, dash, underscore, and dot becomes an underscore.
5. Validation when enabled runs the luac, lua, brace-checker ladder; invalid blocks print a stderr error with a 200-character content preview and are skipped.
6. Write <short>.lua through dh.atomic_write (temp file plus rename, so a crash never leaves a partial file). strict deduplicates existing targets with _unique_path; simple overwrites. Print "[i/total] Created: path <- url".
7. Input disposition (file inputs only): --move renames the input to a unique sibling ending .bak, then atomically rewrites it as a two-line empty table (return on one line, an empty brace pair on the next) and prints the backup path; else --delete-input unlinks it; else --keep-input, or strict without those flags, keeps it; simple without those flags unlinks it and prints a removal line.
8. Print "Total files created: N"; rc 0.

## Constraints

- Stdlib: argparse, collections (defaultdict), fnmatch (fnmatchcase), json, os, pathlib, re, shutil, subprocess, sys, typing. External: from dh import atomic_write, the only dh name used; it writes via temp-plus-rename and must be used for every generated .lua file and the rewritten input.
- ; from __future__ import annotations; __main__ guard raises SystemExit(main()).
- Keep the hand-written quote-aware block parser (no Lua parser dependency) and the three-tier validation ladder with 5 second subprocess timeouts; luac and lua are optional at runtime and their absence must degrade to the brace checker, never crash.
- Keep rglob's scandir-plus-skip-table walk; folderize moves are sequential, no pool.

## Known Issues

- find_plugin_refs matches the basename with the same regexes as the content, so generic single-word patterns can over-classify by filename alone; this merged behavior is intended, keep it.
- find_plugin_refs catches only OSError, so a non-UTF-8 .lua file raises UnicodeDecodeError and aborts folderize. Corrected behavior: treat decode failures like read failures, warn on stderr, and return an empty set.
- lock writes name-to-branch/commit objects rather than lazy.nvim's plain commit-string values; that merged format is contractual.

## Spec Gaps

- The exact regex strings of the roughly 180 PLUGIN_PATTERNS entries are not reproducible from this spec; implement one to four case-insensitive patterns per key covering that plugin's require call, setup call, and bare-name mentions. Match-set differences within these semantics are acceptable.
"""

from __future__ import annotations
import argparse
from collections import defaultdict
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import TYPE_CHECKING, Optional, Sequence

from dh import atomic_write


_RGLIB_SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    ".env",
    "node_modules",
    "site-packages",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".cache",
    "__pypackages__",
    ".gradle",
}


def rglob(root, pattern="*", skip_dirs=None):
    """Path.rglob replacement built on os.scandir.

    Recursively matches `pattern` (fnmatch syntax) below `root`, skipping
    symlinked files and directories and common heavy directories (.git,
    __pycache__, node_modules, venvs, caches, ...). Never follows symlinks.
    """
    if skip_dirs is None:
        skip_dirs = _RGLIB_SKIP_DIRS
    root = Path(root)
    if "/" in pattern:
        # slashed patterns: delegate to pathlib (rare; equivalent semantics)
        return root.rglob(pattern)
    out = []

    def _walk(base):
        try:
            with os.scandir(base) as it:
                entries = list(it)
        except OSError:
            return
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir(follow_symlinks=False) and entry.name not in skip_dirs:
                _walk(entry.path)
            if fnmatchcase(entry.name, pattern):
                out.append(Path(entry.path))

    _walk(str(root))
    return out


PLUGIN_PATTERNS: dict[str, list[str]] = {
    "lazy.nvim": [r"lazy\.setup", r"lazy\.nvim", r'require\(["\']lazy["\']', r"\blazy\b"],
    "packer.nvim": [r"packer\.setup", r"packer\.nvim", r'require\(["\']packer["\']', r"\bpacker\b"],
    "vim-plug": [r"vim-plug", r"plug#begin", r'\bPlug\s+["\']'],
    "telescope": [r"telescope", r'require\(["\']telescope["\']', r"telescope\.setup"],
    "fzf-lua": [r"fzf-lua", r"fzf_lua", r'require\(["\']fzf-lua["\']'],
    "treesitter": [r"treesitter", r"nvim-treesitter", r"tree-sitter", r'require\(["\']nvim-treesitter["\']'],
    "lualine": [r"lualine", r'require\(["\']lualine["\']', r"lualine\.setup"],
    "bufferline": [r"bufferline", r"buffer-line", r'require\(["\']bufferline["\']'],
    "statuscol": [r"statuscol", r"status-column", r'require\(["\']statuscol["\']'],
    "indent-blankline": [r"indent-blankline", r"indent_blankline", r"ibl\.setup", r'require\(["\']ibl["\']'],
    "mini.nvim": [r"mini\.", r'require\(["\']mini\.'],
    "noice": [r"noice", r'require\(["\']noice["\']', r"noice\.setup"],
    "notify": [r"nvim-notify", r"notify\.setup", r'require\(["\']notify["\']'],
    "dressing": [r"dressing", r"dressing\.setup", r'require\(["\']dressing["\']'],
    "dashboard": [r"dashboard-nvim", r"dashboard\.setup", r'require\(["\']dashboard["\']'],
    "alpha": [r"alpha-nvim", r"alpha\.setup", r'require\(["\']alpha["\']'],
    "which-key": [r"which-key", r"which_key", r"whichkey", r'require\(["\']which-key["\']'],
    "legendary": [r"legendary", r"legendary\.setup", r'require\(["\']legendary["\']'],
    "nvim-cmp": [r"nvim-cmp", r"nvim_cmp", r"cmp\.setup", r'require\(["\']cmp["\']', r'require\(["\']cmp_nvim'],
    "lspconfig": [r"lspconfig", r"nvim-lspconfig", r'require\(["\']lspconfig["\']'],
    "mason": [r"mason", r"mason-nvim", r"mason-lspconfig", r"mason\.setup", r'require\(["\']mason["\']'],
    "mason-lspconfig": [r"mason-lspconfig", r"mason_lspconfig", r'require\(["\']mason-lspconfig["\']'],
    "mason-tool-installer": [
        r"mason-tool-installer",
        r"mason_tool_installer",
        r'require\(["\']mason-tool-installer["\']',
    ],
    "null-ls": [r"null-ls", r"null_ls", r'require\(["\']null-ls["\']'],
    "none-ls": [r"none-ls", r"none_ls", r'require\(["\']none-ls["\']'],
    "conform": [r"conform", r"conform\.setup", r'require\(["\']conform["\']'],
    "efm-langserver": [r"efm-langserver", r"efm\.setup", r'require\(["\']efm["\']'],
    "fidget": [r"fidget", r"fidget\.setup", r'require\(["\']fidget["\']'],
    "lsp-status": [r"lsp-status", r"lsp_status", r'require\(["\']lsp-status["\']'],
    "lsp-signature": [r"lsp-signature", r"lsp_signature", r'require\(["\']lsp_signature["\']'],
    "lsp-lines": [r"lsp-lines", r"lsp_lines", r'require\(["\']lsp_lines["\']'],
    "goto-preview": [r"goto-preview", r"goto_preview", r'require\(["\']goto-preview["\']'],
    "lspsaga": [r"lspsaga", r"lspsaga\.setup", r'require\(["\']lspsaga["\']'],
    "lsp-ui": [r"lsp-ui", r"lsp_ui", r'require\(["\']lspconfig["\'].*lsp-ui'],
    "luasnip": [r"luasnip", r"lua-snip", r'require\(["\']luasnip["\']', r"ls\.setup"],
    "snippy": [r"snippy", r"snippy\.setup", r'require\(["\']snippy["\']'],
    "ultisnips": [r"ultisnips", r"UltiSnips", r"ultisnips#"],
    "friendly-snippets": [r"friendly-snippets", r"friendly_snippets", r'require\(["\']friendly-snippets["\']'],
    "gitsigns": [r"gitsigns", r"gitsigns\.setup", r'require\(["\']gitsigns["\']'],
    "neogit": [r"neogit", r"neogit\.setup", r'require\(["\']neogit["\']'],
    "vim-fugitive": [r"vim-fugitive", r"fugitive", r":Git\b"],
    "git-blame": [r"git-blame", r"git_blame", r"gitblame"],
    "gitlinker": [r"gitlinker", r"git-linker", r'require\(["\']gitlinker["\']'],
    "diffview": [r"diffview", r"diffview\.setup", r'require\(["\']diffview["\']'],
    "octo": [r"octo\.nvim", r"octo\.setup", r'require\(["\']octo["\']'],
    "git-conflict": [r"git-conflict", r"git_conflict", r"git-conflict\.setup"],
    "neo-tree": [r"neo-tree", r"neo_tree", r"neotree", r'require\(["\']neo-tree["\']'],
    "nvim-tree": [r"nvim-tree", r"nvim_tree", r'require\(["\']nvim-tree["\']', r"nvim-tree\.setup"],
    "oil": [r"oil\.setup", r"oil\.nvim", r'require\(["\']oil["\']', r"\boil\b"],
    "chad-tree": [r"chad-tree", r"chad_tree", r'require\(["\']nvchad'],
    "harpoon": [r"harpoon", r"harpoon2", r'require\(["\']harpoon["\']', r"harpoon\.setup"],
    "hop": [r"hop\.setup", r"hop\.nvim", r'require\(["\']hop["\']'],
    "leap": [r"leap\.setup", r"leap\.nvim", r'require\(["\']leap["\']'],
    "flash": [r"flash\.setup", r"flash\.nvim", r'require\(["\']flash["\']'],
    "easymotion": [r"easymotion", r"easy-motion", r"vim-easymotion"],
    "marks": [r"marks\.setup", r"marks\.nvim", r'require\(["\']marks["\']'],
    "grapple": [r"grapple", r"grapple\.setup", r'require\(["\']grapple["\']'],
    "arrow": [r"arrow\.setup", r"arrow\.nvim", r'require\(["\']arrow["\']'],
    "surround": [r"nvim-surround", r"surround\.setup", r'require\(["\']nvim-surround["\']'],
    "autopairs": [r"nvim-autopairs", r"autopairs\.setup", r'require\(["\']nvim-autopairs["\']'],
    "comment": [r"comment\.setup", r"nvim-comment", r"Comment\.setup", r'require\(["\']Comment["\']'],
    "ts-comments": [r"ts-comments", r"ts_comments", r'require\(["\']ts-comments["\']'],
    "tcomment": [r"tcomment", r"t-comment", r"vim-tcomment"],
    "vim-commentary": [r"vim-commentary", r"commentary"],
    "dial": [r"dial\.setup", r"dial\.nvim", r'require\(["\']dial["\']'],
    "substitute": [r"substitute\.setup", r"substitute\.nvim", r'require\(["\']substitute["\']'],
    "ultimate-autopair": [r"ultimate-autopair", r"ultimate_autopair"],
    "vim-visual-multi": [r"vim-visual-multi", r"visual-multi", r"visual_multi"],
    "vim-illuminate": [r"illuminate", r"vim-illuminate", r"illuminate\.setup"],
    "todo-comments": [r"todo-comments", r"todo_comments", r"todocomments", r'require\(["\']todo-comments["\']'],
    "twilight": [r"twilight\.setup", r"twilight\.nvim", r'require\(["\']twilight["\']'],
    "zen-mode": [r"zen-mode", r"zen_mode", r'require\(["\']zen-mode["\']', r"zen-mode\.setup"],
    "true-zen": [r"true-zen", r"true_zen", r'require\(["\']true-zen["\']'],
    "colorizer": [r"colorizer", r"nvim-colorizer", r"colorizer\.setup"],
    "highlight-colors": [r"highlight-colors", r"highlight_colors", r"highlight-colors\.setup"],
    "vim-hexokinase": [r"hexokinase", r"vim-hexokinase"],
    "dap": [r"nvim-dap", r"dap\.setup", r'require\(["\']dap["\']', r"\bdap\b"],
    "dap-ui": [r"dap-ui", r"dapui", r"dap_ui", r'require\(["\']dapui["\']'],
    "dap-python": [r"dap-python", r"dap_python", r'require\(["\']dap-python["\']'],
    "dap-go": [r"dap-go", r"dap_go", r'require\(["\']dap-go["\']'],
    "nvim-dap-virtual-text": [r"dap-virtual-text", r"dap_virtual_text", r"nvim-dap-virtual-text"],
    "neotest": [r"neotest", r"neotest\.setup", r'require\(["\']neotest["\']'],
    "vim-test": [r"vim-test", r"vim_test", r"vim-test#"],
    "plenary": [r"plenary", r'require\(["\']plenary["\']'],
    "toggleterm": [r"toggleterm", r"toggle-term", r"toggleterm\.setup", r'require\(["\']toggleterm["\']'],
    "floaterm": [r"floaterm", r"float-term", r"floaterm#"],
    "FTerm": [r"FTerm\.setup", r"ft-nvim", r'require\(["\']FTerm["\']'],
    "auto-session": [r"auto-session", r"auto_session", r"auto-session\.setup"],
    "persistence": [r"persistence\.setup", r"persistence\.nvim", r'require\(["\']persistence["\']'],
    "project": [r"project\.nvim", r"project\.setup", r'require\(["\']project_nvim["\']'],
    "telescope-project": [r"telescope-project", r"telescope_project", r"telescope._extensions.project"],
    "trouble": [r"trouble", r"trouble\.setup", r'require\(["\']trouble["\']'],
    "spectre": [r"spectre", r"spectre\.setup", r'require\(["\']spectre["\']'],
    "nvim-bqf": [r"bnf", r"nvim-bqf", r"bqf\.setup"],
    "vim-ripgrep": [r"vim-ripgrep", r"Ripgrep", r"ripgrep#"],
    "tagbar": [r"tagbar", r"tag-bar", r"tagbar#"],
    "vista": [r"vista", r"vista\.setup", r"vista#"],
    "symbols-outline": [r"symbols-outline", r"symbols_outline", r"symbols-outline\.setup"],
    "aerial": [r"aerial\.setup", r"aerial\.nvim", r'require\(["\']aerial["\']'],
    "vim-dadbod": [r"vim-dadbod", r"dadbod", r"dadbod#"],
    "dadbod-ui": [r"dadbod-ui", r"dadbod_ui", r"dadbod-ui\.setup"],
    "sqlite": [r"sqlite\.lua", r"sqlite", r'require\(["\']sqlite["\']'],
    "vim-go": [r"vim-go", r"vim_go", r"\bgo#"],
    "rust-tools": [r"rust-tools", r"rust_tools", r"rust-tools\.setup"],
    "rustaceanvim": [r"rustaceanvim", r"rustacean\.setup", r'require\(["\']rustaceanvim["\']'],
    "vim-python": [r"vim-python", r"python-mode", r"python-syntax"],
    "vim-javascript": [r"vim-javascript", r"javascript\.vim", r"vim-js"],
    "typescript-tools": [r"typescript-tools", r"typescript\.tools", r"typescript-tools\.setup"],
    "vim-vue": [r"vim-vue", r"vim_vue", r"vue\.vim"],
    "vim-react": [r"vim-react", r"vim_react", r"vim-jsx"],
    "vim-markdown": [r"vim-markdown", r"markdown\.vim", r"vim_markdown"],
    "markdown-preview": [r"markdown-preview", r"markdown_preview", r"markdown-preview\.setup"],
    "vim-tex": [r"vim-tex", r"vimtex", r"latex"],
    "vim-julia": [r"vim-julia", r"julia-vim", r"julia\.vim"],
    "vim-r": [r"vim-r", r"vim_r", r"Nvim-R"],
    "vim-scala": [r"vim-scala", r"scala-vim", r"scala\.vim"],
    "undo-tree": [r"undo-tree", r"undo_tree", r"undotree", r"undo-tree\.setup"],
    "whichkey": [r"whichkey", r"which-key", r"which_key"],
    "vim-repeat": [r"vim-repeat", r"vim_repeat", r"repeat\.vim"],
    "vim-surround": [r"vim-surround", r"vim_surround", r"surround\.vim"],
    "vim-unimpaired": [r"vim-unimpaired", r"unimpaired", r"unimpaired\.vim"],
    "vim-abolish": [r"vim-abolish", r"abolish", r"abolish\.vim"],
    "vim-speeddating": [r"vim-speeddating", r"speeddating", r"speeddating\.vim"],
    "vim-exchange": [r"vim-exchange", r"exchange", r"exchange\.vim"],
    "vim-characterize": [r"vim-characterize", r"characterize", r"characterize\.vim"],
    "vim-textobj": [r"vim-textobj", r"textobj", r"textobj-"],
    "nvim-treesitter-textobjects": [
        r"treesitter-textobjects",
        r"textobjects\.setup",
        r'require\(["\']nvim-treesitter-textobjects["\']',
    ],
    "splitjoin": [r"splitjoin", r"split-join", r"splitjoin\.vim"],
    "vim-sort": [r"vim-sort", r"sort\.vim", r"\bsort#"],
    "vim-easy-align": [r"vim-easy-align", r"easy-align", r"easy_align", r"easy-align\.setup"],
    "tabular": [r"tabular", r"tabular#", r"tabular\.vim"],
    "vim-argwrap": [r"vim-argwrap", r"argwrap", r"argwrap\.vim"],
    "prettier": [r"prettier", r"prettier\.setup", r"vim-prettier", r"prettier-nvim"],
    "eslint": [r"eslint", r"eslint\.setup", r"vim-eslint", r"eslint-nvim"],
    "stylelint": [r"stylelint", r"stylelint\.setup", r"vim-stylelint"],
    "ale": [r"\bale\b", r"ale\.vim", r"ale#", r"vim-ale"],
    "vim-lint": [r"vim-lint", r"vim_lint", r"lint\.vim"],
    "nvim-web-devicons": [
        r"nvim-web-devicons",
        r"web-devicons",
        r"devicons\.setup",
        r'require\(["\']nvim-web-devicons["\']',
    ],
    "lspkind": [r"lspkind", r"lsp-kind", r"lspkind\.setup", r'require\(["\']lspkind["\']'],
    "vim-devicons": [r"vim-devicons", r"vim_devicons", r"devicons"],
    "nerd-fonts": [r"nerd-fonts", r"nerd_fonts", r"nerdfonts"],
    "tokyonight": [r"tokyonight", r"tokyo-night", r"tokyonight\.setup", r"tokyonight\.load"],
    "catppuccin": [r"catppuccin", r"catppuccin\.setup", r"catppuccin\.load"],
    "onedark": [r"onedark", r"one-dark", r"onedark\.setup", r"onedark\.load"],
    "gruvbox": [r"gruvbox", r"gruvbox\.setup", r"gruvbox\.load"],
    "nord": [r"nord", r"nord\.setup", r"nord\.load"],
    "rose-pine": [r"rose-pine", r"rose_pine", r"rose-pine\.setup", r"rose-pine\.load"],
    "kanagawa": [r"kanagawa", r"kanagawa\.setup", r"kanagawa\.load"],
    "github-theme": [r"github-theme", r"github_theme", r"github-theme\.setup"],
    "dracula": [r"dracula", r"dracula\.setup", r"dracula\.load"],
    "everforest": [r"everforest", r"ever-forest", r"everforest\.setup"],
    "material": [r"material\.setup", r"material\.load", r"material-theme"],
    "nightfox": [r"nightfox", r"night-fox", r"nightfox\.setup"],
    "ayu": [r"ayu", r"ayu-vim", r"ayu\.setup"],
    "solarized": [r"solarized", r"solarized\.setup", r"solarized\.load"],
    "melange": [r"melange", r"melange\.setup", r"melange\.load"],
    "vim-colorschemes": [r"vim-colorschemes", r"colorschemes", r"vim_colorschemes"],
    "impatient": [r"impatient", r"impatient\.setup", r"impatient\.nvim"],
    "vim-startuptime": [r"vim-startuptime", r"startuptime", r"vim_startuptime"],
    "profile": [r"profile\.nvim", r"profile\.setup", r'require\(["\']profile["\']'],
    "vim-which-key": [r"vim-which-key", r"vim_which_key", r"vim-whichkey"],
    "keys": [r"keys\.setup", r"keys\.nvim", r'require\(["\']keys["\']'],
    "cheatsheet": [r"cheatsheet", r"cheat-sheet", r"cheat\.setup"],
    "vim-help": [r"vim-help", r"help\.vim", r"vim_help"],
    "vim-tmux": [r"vim-tmux", r"tmux\.vim", r"vim_tmux", r"tmux-navigator"],
    "tmux-navigator": [r"tmux-navigator", r"tmux_navigator", r"tmux-navigator\.setup"],
    "vim-tmux-navigator": [r"vim-tmux-navigator", r"vim_tmux_navigator"],
    "window-picker": [r"window-picker", r"window_picker", r"window-picker\.setup"],
    "winshift": [r"winshift", r"win-shift", r"winshift\.setup"],
    "vim-maximizer": [r"vim-maximizer", r"vim_maximizer", r"maximizer\.vim"],
    "focus": [r"focus\.nvim", r"focus\.setup", r'require\(["\']focus["\']'],
    "scrollbar": [r"scrollbar", r"scroll-bar", r"scrollbar\.setup"],
    "nvim-scrollview": [r"nvim-scrollview", r"scrollview", r"scrollview\.setup"],
    "smoothscroll": [r"smoothscroll", r"smooth-scroll", r"smooth-scroll\.setup"],
    "neoscroll": [r"neoscroll", r"neo-scroll", r"neoscroll\.setup"],
    "vim-smoothie": [r"vim-smoothie", r"smoothie", r"smoothie\.vim"],
    "vim-remote": [r"vim-remote", r"remote\.vim", r"vim_remote"],
    "netrw": [r"netrw", r"netrw\.vim", r"netrw#"],
    "vim-ssh": [r"vim-ssh", r"ssh\.vim", r"vim_ssh"],
    "vim-scp": [r"vim-scp", r"scp\.vim", r"vim_scp"],
    "vim-obsession": [r"vim-obsession", r"obsession", r"obsession\.vim"],
    "vim-startify": [r"vim-startify", r"startify", r"startify#"],
    "vim-projectionist": [r"vim-projectionist", r"projectionist", r"projectionist#"],
    "vim-dispatch": [r"vim-dispatch", r"dispatch\.vim", r"dispatch#"],
    "vim-eunuch": [r"vim-eunuch", r"eunuch", r"eunuch\.vim"],
    "vim-rails": [r"vim-rails", r"rails\.vim", r"vim_rails"],
    "vim-ruby": [r"vim-ruby", r"ruby\.vim", r"vim_ruby"],
    "vim-elixir": [r"vim-elixir", r"elixir\.vim", r"vim_elixir"],
    "vim-clojure": [r"vim-clojure", r"clojure\.vim", r"vim_clojure"],
    "vim-haskell": [r"vim-haskell", r"haskell\.vim", r"vim_haskell"],
    "vim-lua": [r"vim-lua", r"lua\.vim", r"vim_lua"],
    "vim-rust": [r"vim-rust", r"rust\.vim", r"vim_rust"],
    "vim-crystal": [r"vim-crystal", r"crystal\.vim", r"vim_crystal"],
    "vim-nim": [r"vim-nim", r"nim\.vim", r"vim_nim"],
    "vim-zig": [r"vim-zig", r"zig\.vim", r"vim_zig"],
    "vim-dart": [r"vim-dart", r"dart\.vim", r"vim_dart"],
    "vim-flutter": [r"vim-flutter", r"flutter\.vim", r"vim_flutter"],
    "vim-kotlin": [r"vim-kotlin", r"kotlin\.vim", r"vim_kotlin"],
    "vim-swift": [r"vim-swift", r"swift\.vim", r"vim_swift"],
    "vim-solidity": [r"vim-solidity", r"solidity\.vim", r"vim_solidity"],
    "vim-php": [r"vim-php", r"php\.vim", r"vim_php"],
    "vim-perl": [r"vim-perl", r"perl\.vim", r"vim_perl"],
    "vim-raku": [r"vim-raku", r"raku\.vim", r"vim_raku"],
}
RENAME_MAP: dict[str, str] = {
    "nvim-lspconfig": "lsp",
    "nvim-treesitter": "treesitter",
    "nvim-cmp": "cmp",
    "nvim-lint": "lint",
    "nvim-dap": "dap",
    "nvim-dap-ui": "dap-ui",
    "nvim-dap-virtual-text": "dap-virtual-text",
    "nvim-dap-python": "dap-python",
    "nvim-surround": "surround",
    "nvim-autopairs": "autopairs",
    "nvim-colorizer": "colorizer",
    "nvim-notify": "notify",
    "nvim-bqf": "bqf",
    "nvim-illuminate": "illuminate",
}


def _unique_path(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix, parent = path.stem, path.suffix, path.parent
    n = 1
    while True:
        candidate = parent / f"{stem}_{n}{suffix}"
        if not candidate.exists():
            return candidate
        n += 1


def find_plugin_refs(path: Path, patterns: dict[str, list[str]] = PLUGIN_PATTERNS) -> set[str]:

    found: set[str] = set()
    try:
        content = path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"Error reading {path}: {exc}", file=sys.stderr)
        return found
    fname = path.name.lower()
    for name, pats in patterns.items():
        for pat in pats:
            if re.search(pat, content, re.IGNORECASE):
                found.add(name)
                break
        for pat in pats:
            if re.search(pat, fname, re.IGNORECASE):
                found.add(name)
                break
    return found


def _safe_move(src: Path, dest_dir: Path) -> Path:

    dest_dir.mkdir(exist_ok=True)
    dest = dest_dir / src.name
    if dest.exists() and dest != src:
        stem, suffix = src.stem, src.suffix
        n = 1
        while dest.exists():
            dest = dest_dir / f"{stem}_{n}{suffix}"
            n += 1
        print(f"  ⚠️  Name conflict: {src.name} → {dest.name}")
    shutil.move(str(src), str(dest))
    return dest


def cmd_folderize(args: argparse.Namespace) -> int:

    root = Path.cwd()
    lua_files = list(rglob(root, "*.lua"))
    if not lua_files:
        print("No .lua files found in the current directory tree.")
        return 0
    print(f"Found {len(lua_files)} .lua files")
    print("Scanning for plugin references...\n")
    by_plugin: dict[str, list[Path]] = defaultdict(list)
    unclassified: list[Path] = []
    for path in lua_files:
        refs = find_plugin_refs(path)
        rel = path.relative_to(root)
        if refs:
            for ref in refs:
                by_plugin[ref].append(path)
            print(f"  {rel}: {','.join(sorted(refs))}")
        else:
            unclassified.append(path)
            print(f"  {rel}: No plugins detected")
    print("\n" + "=" * 40)
    print("Organization Plan:")
    print("=" * 40)
    for name in sorted(by_plugin):
        files = by_plugin[name]
        print(f"\n📁 {name}/ ({len(files)} files)")
        for p in files:
            print(f"  → {p.relative_to(root)}")
    if unclassified:
        print(f"\n📁 unclassified/ ({len(unclassified)} files)")
        for p in unclassified:
            print(f"  → {p.relative_to(root)}")
    if args.dry_run:
        print("\n[DRY RUN] No files were moved. Run without --dry-run to organize files.")
        return 0
    answer = input("\nProceed with moving files? (y/N): ").strip().lower()
    if answer not in ("y", "yes"):
        print("Operation cancelled.")
        return 0
    print("\nMoving files...")
    moved = 0
    for name, files in by_plugin.items():
        target_dir = root / name
        for src in files:
            try:
                dest = _safe_move(src, target_dir)
                moved += 1
                print(f"  ✓ {src.relative_to(root)} → {dest.relative_to(root)}")
            except Exception as exc:
                print(f"  ✗ Failed to move {src}: {exc}")
    if unclassified:
        target_dir = root / "unclassified"
        for src in unclassified:
            try:
                dest = _safe_move(src, target_dir)
                moved += 1
                print(f"  ✓ {src.relative_to(root)} → {dest.relative_to(root)}")
            except Exception as exc:
                print(f"  ✗ Failed to move {src}: {exc}")
    print(f"\n✅ Completed! Moved {moved} files.")
    return 0


def _git_info(repo: Path) -> tuple[Optional[str], Optional[str]]:

    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=repo, stderr=subprocess.DEVNULL, text=True
        ).strip()
        branch = subprocess.check_output(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=repo, stderr=subprocess.DEVNULL, text=True
        ).strip()
        return commit, branch
    except subprocess.CalledProcessError:
        return None, None


def cmd_lock_main(args: argparse.Namespace) -> int:

    lazy_dir = Path(args.lazy_dir).expanduser()
    output = Path(args.output).expanduser()
    print("Generating lazy-lock.json for Neovim plugins...")
    print(f"Scanning: {lazy_dir}")
    print(f"Output:   {output}")
    print("-" * 40)
    if not lazy_dir.exists():
        print(f"Error: Lazy directory not found at {lazy_dir}")
        print("\nFailed to generate lock file.")
        return 1
    output.parent.mkdir(parents=True, exist_ok=True)
    lock_data: dict[str, dict[str, str]] = {}
    for entry in sorted(lazy_dir.iterdir()):
        if not entry.is_dir():
            continue
        name = entry.name
        if not (entry / ".git").exists():
            print(f"Skipping {name}: Not a git repository")
            continue
        commit, branch = _git_info(entry)
        if commit and branch:
            lock_data[name] = {"branch": branch, "commit": commit}
            print(f"✓ {name}: {commit[:8]} ({branch})")
        else:
            print(f"✗ {name}: Failed to get git information")
    try:
        with open(output, "w", encoding="utf-8") as fh:
            json.dump(lock_data, fh, indent=2)
            fh.write("\n")
    except OSError as exc:
        print(f"Error writing lock file: {exc}")
        print("\nFailed to generate lock file.")
        return 1
    print(f"\n✓ Successfully wrote lock file to {output}")
    print(f"  Total plugins: {len(lock_data)}")
    print("\nDone! You can now use this lock file with lazy.nvim.")
    return 0


def _find_block(text: str, start: int) -> Optional[tuple[int, int]]:
    if start >= len(text) or text[start] != "{":
        return None
    depth = 0
    in_str = False
    quote: Optional[str] = None
    escaped = False
    for i in range(start, len(text)):
        ch = text[i]
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch in ("'", '"'):
            if not in_str:
                in_str, quote = True, ch
            elif ch == quote:
                in_str, quote = False, None
            continue
        if in_str:
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return (start, i + 1)
    return None


def _split_top_level(body: str) -> list[str]:
    entries: list[str] = []
    i, n = 0, len(body)
    while i < n:
        ch = body[i]
        if ch in " \t\n\r,":
            i += 1
            continue
        if ch == "{":
            span = _find_block(body, i)
            if span:
                start, end = span
                entries.append(body[start:end].strip())
                i = end
                continue
        j = i
        depth = 0
        in_str = False
        quote: Optional[str] = None
        escaped = False
        while j < n:
            c = body[j]
            if escaped:
                escaped = False
                j += 1
                continue
            if c == "\\":
                escaped = True
                j += 1
                continue
            if c in ("'", '"'):
                if not in_str:
                    in_str, quote = True, c
                elif c == quote:
                    in_str, quote = False, None
                j += 1
                continue
            if in_str:
                j += 1
                continue
            if c in "({[":
                depth += 1
            elif c in ")}]":
                depth -= 1
            elif c == "," and depth == 0:
                break
            j += 1
        i = j + 1 if j < n else n
    return entries


_URL_PATTERNS: tuple[str, str, str, str] = (
    r'"([^"]+/[^"]+)"',
    r"'([^']+/[^']+)'",
    r'\[\s*"([^"]+/[^"]+)"\s*\]',
    r"\[\s*'([^']+/[^']+)'\s*\]",
)


def _extract_plugin_url(block: str) -> Optional[str]:

    for pat in _URL_PATTERNS:
        m = re.search(pat, block)
        if m:
            return m.group(1)
    m = re.search(r'["\']([a-zA-Z0-9_-]+/[a-zA-Z0-9._-]+)["\']', block)
    return m.group(1) if m else None


def _format_plugin_block(block: str) -> str:
    lines = [ln.strip() for ln in block.strip().split("\n")]
    body = "\n".join(lines).strip()
    if body.startswith("return"):
        return body
    if body.startswith("{"):
        return f"return {body}"
    return f"return {{\n  {body}\n}}"


def _balanced_braces(code: str) -> bool:
    pairs = {"(": ")", "[": "]", "{": "}"}
    stack: list[str] = []
    in_str = False
    quote: Optional[str] = None
    escaped = False
    for ch in code:
        if escaped:
            escaped = False
            continue
        if ch == "\\":
            escaped = True
            continue
        if ch in ("'", '"'):
            if not in_str:
                in_str, quote = True, ch
            elif ch == quote:
                in_str, quote = False, None
            continue
        if in_str:
            continue
        if ch in pairs:
            stack.append(ch)
        elif ch in pairs.values() and (not stack or pairs[stack.pop()] != ch):
            return False
    return not stack and not in_str


def _lua_syntax_valid(code: str) -> bool:

    try:
        proc = subprocess.run(["luac", "-p", "-"], input=code.encode(), capture_output=True, timeout=5, check=False)
        return proc.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    try:
        wrapped = f"return (function() {code} end)()"
        proc = subprocess.run(["lua", "-e", wrapped], capture_output=True, timeout=5, check=False)
        return proc.returncode == 0
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return _balanced_braces(code)


def cmd_split(args: argparse.Namespace) -> int:

    strict = args.engine == "strict"
    do_validate = args.validate if args.validate is not None else strict
    use_rename_map = args.rename_map if args.rename_map is not None else strict
    sanitize_names = args.sanitize if args.sanitize is not None else (not strict)
    input_path: Optional[Path]
    if args.input == "-":
        if sys.stdin.isatty():
            print("Error: no input file given (stdin is a TTY)", file=sys.stderr)
            return 1
        source = sys.stdin.read()
        input_path = None
    else:
        input_path = Path(args.input)
        if not input_path.exists():
            print(f"Error: File not found: {input_path}", file=sys.stderr)
            return 1
        source = input_path.read_text(encoding="utf-8")
    if args.output is not None:
        out_dir = Path(args.output)
    elif strict:
        out_dir = Path()
    else:
        out_dir = Path("plugins")
    out_dir.mkdir(parents=True, exist_ok=True)
    ret_idx = source.find("return")
    if ret_idx == -1:
        ret_idx = 0
    brace_idx = source.find("{", ret_idx)
    if brace_idx == -1:
        print("Error: No table found in file", file=sys.stderr)
        return 1
    span = _find_block(source, brace_idx)
    if not span:
        print("Error: Unbalanced braces in file", file=sys.stderr)
        return 1
    _, end = span
    body = source[brace_idx + 1 : end - 1]
    specs = _split_top_level(body)
    created: list[Path] = []
    total = len(specs)
    for idx, spec in enumerate(specs, 1):
        if not spec.strip() or spec.strip() == "{}":
            continue
        url = _extract_plugin_url(spec)
        if not url:
            print(f"Warning: Could not parse plugin name from block, skipping:\n{spec[:100]}...", file=sys.stderr)
            continue
        short = url.split("/")[-1].removesuffix(".nvim")
        if use_rename_map:
            short = RENAME_MAP.get(short, short)
        if sanitize_names:
            short = re.sub(r"[^a-zA-Z0-9\-_.]", "_", short)
        content = _format_plugin_block(spec)
        if do_validate and not _lua_syntax_valid(content):
            print(f"Error: Invalid Lua syntax for {url}, skipping", file=sys.stderr)
            print(f"Content:\n{content[:200]}...", file=sys.stderr)
            continue
        out_path = out_dir / f"{short}.lua"
        if strict:
            out_path = _unique_path(out_path)
        atomic_write(out_path, content, encoding="utf-8")
        created.append(out_path)
        print(f"[{idx}/{total}] Created: {out_path} <- {url}")
    if input_path is not None:
        if args.move:
            backup = _unique_path(input_path.with_suffix(input_path.suffix + ".bak"))
            input_path.rename(backup)
            atomic_write(input_path, "return {\n}\n", encoding="utf-8")
            print(f"Replaced {input_path} with empty table (backup: {backup})")
        elif args.delete_input:
            input_path.unlink()
            print(f"{input_path} removed.")
        elif args.keep_input:
            pass
        elif strict:
            pass
        else:
            input_path.unlink()
            print(f"{input_path} removed.")
    print(f"\nTotal files created: {len(created)}")
    return 0


def build_parser() -> argparse.ArgumentParser:

    parser = argparse.ArgumentParser(
        prog="nvim_plugin_toolbox.py", description="Unified Neovim plugin helper (folderize / lock / split)."
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_folder = sub.add_parser("folderize", help="Move .lua files into per-plugin folders based on reference regexes.")
    p_folder.add_argument("-d", "--dry-run", action="store_true", help="Show the plan without moving files.")
    p_folder.set_defaults(func=cmd_folderize)
    p_lock = sub.add_parser("lock", help="Generate lazy-lock.json from installed lazy.nvim plugins.")
    p_lock.add_argument(
        "-l",
        "--lazy-dir",
        default=str(Path.home() / ".local" / "share" / "nvim" / "lazy"),
        help="Directory containing installed plugin git repos (default: ~/.local/share/nvim/lazy).",
    )
    p_lock.add_argument(
        "-O",
        "--output",
        default=str(Path.home() / ".config" / "nvim" / "lazy-lock.json"),
        help="Path of the lazy-lock.json file to write (default: ~/.config/nvim/lazy-lock.json).",
    )
    p_lock.set_defaults(func=cmd_lock_main)
    p_split = sub.add_parser("split", help="Split a Lua plugin-spec table into one file per plugin.")
    p_split.add_argument("input", nargs="?", default="-", help="Input .lua file, or '-' for stdin (default: '-').")
    p_split.add_argument(
        "-o",
        "--output",
        default=None,
        help="Output directory. Defaults: '.' for --engine strict, 'plugins' for --engine simple.",
    )
    p_split.add_argument(
        "-e",
        "--engine",
        choices=["strict", "simple"],
        default="strict",
        help="strict = split_lua_plugins.py behavior (validation + rename map); "
        "simple = split_plugins.py behavior (no validation, sanitized names).",
    )
    p_split.add_argument(
        "-v",
        "--validate",
        dest="validate",
        action="store_true",
        default=None,
        help="Validate Lua syntax of generated files (default: strict).",
    )
    p_split.add_argument(
        "-n", "--no-validate", dest="validate", action="store_false", help="Skip Lua syntax validation."
    )
    p_split.add_argument(
        "-r",
        "--rename-map",
        dest="rename_map",
        action="store_true",
        default=None,
        help="Apply built-in short-name rename map (default: strict).",
    )
    p_split.add_argument(
        "-N", "--no-rename-map", dest="rename_map", action="store_false", help="Do not apply the rename map."
    )
    p_split.add_argument(
        "-s",
        "--sanitize",
        dest="sanitize",
        action="store_true",
        default=None,
        help="Sanitize file names (default: simple).",
    )
    p_split.add_argument(
        "-S", "--no-sanitize", dest="sanitize", action="store_false", help="Do not sanitize file names."
    )
    p_split.add_argument(
        "-m",
        "--move",
        action="store_true",
        help="Backup the input file and replace it with an empty table (`return {\\n}`).",
    )
    p_split.add_argument("-k", "--keep-input", action="store_true", help="Do not delete or modify the input file.")
    p_split.add_argument(
        "-D",
        "--delete-input",
        action="store_true",
        help="Delete the input file after splitting (default for --engine simple).",
    )
    p_split.set_defaults(func=cmd_split)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    rc = args.func(args)
    return int(rc) if rc is not None else 0


if __name__ == "__main__":
    raise SystemExit(main())
