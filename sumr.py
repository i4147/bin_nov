#!/data/data/com.termux/files/usr/bin/env python
"""PROMPT: Implement a unified text summarization CLI with two subcommands (summarize and scores) and three backends: an NLTK frequency summarizer, a simpler NLTK variant, and the sumy library.

## Goal
Summarize a plain-text file into its most relevant sentences, optionally saving the result next to the input; the scores subcommand dumps per-sentence relevance scores sorted descending. Termux CLI; needs the pip packages nltk and sumy plus nltk data (punkt tokenizers, stopwords corpora).

## Interface
Helpers:
- read_text(path: Path) -> str: utf-8 read.
- write_text(path: Path, content: str) -> None: mkdir parents, then write utf-8.
- default_summary_path(input_path: Path) -> Path: sibling file "{stem}_summary.txt".
- preview(text: str, limit: int = 500) -> str: the text unchanged when within the limit, else the first limit characters plus "...".
NLTKFrequencySummarizer (frequency-based, pure NLTK):
- VARIANTS = ("summa", "simple"); __init__(language="english", variant="summa") loads nltk stopwords for the language (unknown variant raises ValueError; missing corpora surface as errors to the caller).
- summarize_by_ratio(text, ratio=0.3) -> str: empty or non-str input returns ""; ratio outside (0, 1] raises ValueError; keeps max(1, int(sentence_count * ratio)) sentences.
- summarize_by_count(text, count=3) -> str: count below 1 raises ValueError; returns the whole preprocessed text when it has at most count sentences (the ratio path similarly returns the text when a single sentence remains).
- get_scores(text) -> dict[str, float]: sentence -> score.
- Internal pipeline: _preprocess collapses whitespace runs to single spaces; _tokenize_sentences uses nltk sent_tokenize and keeps stripped sentences with more than 2 words; _word_frequencies word-tokenizes lowercased sentences keeping alphanumeric non-stopword tokens in a Counter - variant "summa" normalizes each count by the total kept-token count (when nonzero), variant "simple" keeps raw counts; _score_sentences divides the summed token frequencies by the token count (simple: every token; summa: only relevant tokens; 0.0 when the denominator is zero); _select_top picks the k highest-scoring sentence indices by score descending and returns them re-sorted ascending so output preserves original text order.
- sumy_summarize(text, count=5, method="lexrank", language="english") -> str: sumy PlaintextParser.from_string with Tokenizer(language), Stemmer(language); method dispatch lexrank/lsa/textrank to the matching summarizer (unknown raises ValueError); stop_words = sumy get_stop_words(language); returns the selected sentences joined by single spaces as strings.
- cmd_summarize(args) -> int; cmd_scores(args) -> int; build_parser() -> argparse.ArgumentParser; main(argv: Optional[Sequence[str]] = None) -> int; entry raise SystemExit(main()).
CLI (prog "summarizer.py", RawDescriptionHelpFormatter, epilog = module docstring, required subparsers metavar COMMAND):
- summarize: input (Path, required); -b/--backend choices nltk|nltk-simple|sumy default nltk; -m/--method choices lexrank|lsa|textrank default lexrank (sumy only); -c/--count int default None; -r/--ratio float default None (nltk only, overrides count); -l/--language default english; -o/--output Path default None; --no-save store_true; -q/--quiet store_true.
- scores: input (Path, required); -b/--backend choices ("nltk",) default nltk; -l/--language default english; -n/--top int default None.

## Behavior & Invariants
summarize backend selection: sumy -> count defaults to 5; nltk-simple -> NLTKFrequencySummarizer variant "simple" with summarize_by_count, count default 5; nltk -> variant "summa": --ratio wins over --count, else --count when given, else ratio 0.3. Saving: unless --no-save the summary is written to --output or the default sibling path and "Summary saved to '{path}'" is printed (suppressed by -q); unless -q, a blank line and preview(summary) are printed. Output sentences always follow original text order.
scores: variant "summa", get_scores, sorted by score descending, truncated to the -n top when given; each line "Score: {score:.4f} | {first 60 characters of sentence}...".
main dispatch: summarize or scores handlers; FileNotFoundError prints "Error: file '{input}' not found" to stderr and returns 1; ImportError prints "Error: missing dependency ({exc}). Install with: pip install nltk sumy" and returns 1; any other exception prints "Error: {exc}" and returns 1; success returns 0.

## Constraints
Stdlib: argparse, collections.Counter, pathlib, re, sys, typing. Third-party as used: nltk (nltk.corpus.stopwords.words(language); nltk.tokenize sent_tokenize and word_tokenize - imported inside methods; punkt and stopwords data must exist at runtime); sumy (PlaintextParser, Tokenizer, Stemmer, LexRankSummarizer, LsaSummarizer, TextRankSummarizer, get_stop_words - imported inside sumy_summarize). Keep the lazy imports so --help works without the packages, the two-variant scoring design, and original-order sentence output. Shebang: #!/data/data/com.termux/files/usr/bin/env python; from __future__ import annotations required; main guarded.
"""

from __future__ import annotations
import argparse
from collections import Counter
from pathlib import Path
import re
import sys
from typing import Dict, List, Optional, Sequence


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def default_summary_path(input_path: Path) -> Path:
    return input_path.with_name(input_path.stem + "_summary.txt")


def preview(text: str, limit: int = 500) -> str:
    return text if len(text) <= limit else text[:limit] + "..."


class NLTKFrequencySummarizer:
    VARIANTS = ("summa", "simple")

    def __init__(self, language: str = "english", variant: str = "summa") -> None:
        from nltk.corpus import stopwords

        if variant not in self.VARIANTS:
            raise ValueError(f"Unknown nltk variant {variant!r}; choose one of {self.VARIANTS}")

        self.language: str = language
        self.variant: str = variant
        self.stop_words = set(stopwords.words(language))

    def summarize_by_ratio(self, text: str, ratio: float = 0.3) -> str:
        if not text or not isinstance(text, str):
            return ""
        if not 0 < ratio <= 1:
            raise ValueError("Ratio must be between 0 and 1")

        text = self._preprocess(text)
        sentences = self._tokenize_sentences(text)
        if len(sentences) <= 1:
            return text

        k = max(1, int(len(sentences) * ratio))
        freqs = self._word_frequencies(sentences)
        scores = self._score_sentences(sentences, freqs)
        top = self._select_top(scores, k)
        return " ".join(sentences[i] for i in top)

    def summarize_by_count(self, text: str, count: int = 3) -> str:
        if not text or not isinstance(text, str):
            return ""
        if count < 1:
            raise ValueError("Number of sentences must be >= 1")

        text = self._preprocess(text)
        sentences = self._tokenize_sentences(text)
        if len(sentences) <= count:
            return text

        freqs = self._word_frequencies(sentences)
        scores = self._score_sentences(sentences, freqs)
        top = self._select_top(scores, count)
        return " ".join(sentences[i] for i in top)

    def get_scores(self, text: str) -> dict[str, float]:
        text = self._preprocess(text)
        sentences = self._tokenize_sentences(text)
        freqs = self._word_frequencies(sentences)
        scores = self._score_sentences(sentences, freqs)
        return {sentences[i]: s for i, s in scores.items()}

    @staticmethod
    def _preprocess(text: str) -> str:
        return re.sub(r"\s+", " ", text).strip()

    def _tokenize_sentences(self, text: str) -> list[str]:

        from nltk.tokenize import sent_tokenize

        return [s.strip() for s in sent_tokenize(text) if len(s.split()) > 2]

    def _word_frequencies(self, sentences: Sequence[str]) -> dict[str, float]:

        from nltk.tokenize import word_tokenize

        counter: Counter = Counter()
        total = 0
        for sentence in sentences:
            for token in word_tokenize(sentence.lower()):
                if token.isalnum() and token not in self.stop_words:
                    counter[token] += 1
                    total += 1

        if self.variant == "summa" and total > 0:
            for token in counter:
                counter[token] /= total
        return dict(counter)

    def _score_sentences(self, sentences: Sequence[str], freqs: dict[str, float]) -> dict[int, float]:

        from nltk.tokenize import word_tokenize

        scores: dict[int, float] = {}
        for i, sentence in enumerate(sentences):
            tokens = word_tokenize(sentence.lower())
            if self.variant == "simple":
                score = sum(freqs.get(t, 0) for t in tokens)
                n = len(tokens)
            else:
                relevant = [t for t in tokens if t.isalnum() and t not in self.stop_words]
                score = sum(freqs.get(t, 0) for t in relevant)
                n = len(relevant)
            scores[i] = score / n if n else 0.0
        return scores

    @staticmethod
    def _select_top(scores: dict[int, float], k: int) -> list[int]:
        top = sorted(scores.keys(), key=lambda i: scores[i], reverse=True)[:k]
        return sorted(top)


def sumy_summarize(text: str, count: int = 5, method: str = "lexrank", language: str = "english") -> str:

    from sumy.nlp.stemmers import Stemmer
    from sumy.nlp.tokenizers import Tokenizer
    from sumy.parsers.plaintext import PlaintextParser
    from sumy.summarizers.lex_rank import LexRankSummarizer
    from sumy.summarizers.lsa import LsaSummarizer
    from sumy.summarizers.text_rank import TextRankSummarizer
    from sumy.utils import get_stop_words

    parser = PlaintextParser.from_string(text, Tokenizer(language))
    stemmer = Stemmer(language)

    if method == "lexrank":
        summarizer = LexRankSummarizer(stemmer)
    elif method == "lsa":
        summarizer = LsaSummarizer(stemmer)
    elif method == "textrank":
        summarizer = TextRankSummarizer(stemmer)
    else:
        raise ValueError(f"Unknown summarization method: {method}")

    summarizer.stop_words = get_stop_words(language)
    sentences = summarizer(parser.document, count)
    return " ".join(str(s) for s in sentences)


def cmd_summarize(args: argparse.Namespace) -> int:
    text = read_text(args.input)

    if args.backend == "sumy":
        count = args.count if args.count is not None else 5
        summary = sumy_summarize(text, count=count, method=args.method, language=args.language)

    elif args.backend == "nltk-simple":
        count = args.count if args.count is not None else 5
        summarizer = NLTKFrequencySummarizer(language=args.language, variant="simple")
        summary = summarizer.summarize_by_count(text, count=count)

    else:  # "nltk"
        summarizer = NLTKFrequencySummarizer(language=args.language, variant="summa")
        if args.ratio is not None:
            summary = summarizer.summarize_by_ratio(text, ratio=args.ratio)
        elif args.count is not None:
            summary = summarizer.summarize_by_count(text, count=args.count)
        else:
            summary = summarizer.summarize_by_ratio(text, ratio=0.3)

    if not args.no_save:
        out_path = args.output or default_summary_path(args.input)
        write_text(out_path, summary)
        if not args.quiet:
            print(f"Summary saved to '{out_path}'")

    if not args.quiet:
        print()
        print(preview(summary))

    return 0


def cmd_scores(args: argparse.Namespace) -> int:
    text = read_text(args.input)
    summarizer = NLTKFrequencySummarizer(language=args.language, variant="summa")
    scores = summarizer.get_scores(text)

    items = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    if args.top is not None:
        items = items[: args.top]

    for sentence, score in items:
        print(f"Score: {score:.4f} | {sentence[:60]}...")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="summarizer.py",
        description="Unified text summarizer (NLTK / NLTK-simple / Sumy).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    p = sub.add_parser(
        "summarize",
        help="Produce a summary of a text file.",
        description="Summarize an input text file using the chosen backend.",
    )
    p.add_argument("input", type=Path, help="Input text file.")
    p.add_argument(
        "-b",
        "--backend",
        choices=("nltk", "nltk-simple", "sumy"),
        default="nltk",
        help="Summarization backend (default: nltk).",
    )
    p.add_argument(
        "-m",
        "--method",
        choices=("lexrank", "lsa", "textrank"),
        default="lexrank",
        help="Sumy algorithm (sumy backend only; default: lexrank).",
    )
    p.add_argument(
        "-c",
        "--count",
        type=int,
        default=None,
        help="Number of sentences to keep. Defaults: 3 for nltk, 5 for nltk-simple and sumy.",
    )
    p.add_argument(
        "-r",
        "--ratio",
        type=float,
        default=None,
        help="Fraction of sentences to keep (nltk backend only). Overrides --count. Default for nltk: 0.3.",
    )
    p.add_argument(
        "-l", "--language", default="english", help="Language for stopwords/tokenization (default: english)."
    )
    p.add_argument("-o", "--output", type=Path, default=None, help="Output file (default: <input>_summary.txt).")
    p.add_argument(
        "--no-save",
        action="store_true",
        help="Do not write the summary to disk; only print it (preserves summa.py's stdout-only behavior).",
    )
    p.add_argument(
        "-q", "--quiet", action="store_true", help="Suppress the printed preview (still writes the output file)."
    )

    q = sub.add_parser(
        "scores",
        help="Print per-sentence scores (nltk backend only).",
        description="Dump per-sentence scores, sorted descending.",
    )
    q.add_argument("input", type=Path, help="Input text file.")
    q.add_argument("-b", "--backend", choices=("nltk",), default="nltk", help="Backend (only nltk supports scoring).")
    q.add_argument(
        "-l", "--language", default="english", help="Language for stopwords/tokenization (default: english)."
    )
    q.add_argument("-n", "--top", type=int, default=None, help="Only show the top N highest-scoring sentences.")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "summarize":
            return cmd_summarize(args)
        if args.command == "scores":
            return cmd_scores(args)
        parser.print_help()
        return 1
    except FileNotFoundError:
        print(f"Error: file '{args.input}' not found", file=sys.stderr)
        return 1
    except ImportError as exc:
        print(f"Error: missing dependency ({exc}). Install with: pip install nltk sumy", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 — surface any backend error
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
