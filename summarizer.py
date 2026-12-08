#!/data/data/com.termux/files/usr/bin/env python
from __future__ import annotations
from pathlib import Path
import sys
from typing import Any


class LanguageProcessor(object):
    def __init__(self, language: Any) -> None:
        from nltk import corpus, stem

        self.language = language
        self.stopwords = corpus.stopwords.words(language)
        self.stemmer = stem.SnowballStemmer(language)

    def split_sentences(self, text: str):
        from nltk import tokenize

        return tokenize.sent_tokenize(text, self.language)

    def extract_significant_words(self, sentence: Any):
        from nltk import tokenize

        return set((word for word in tokenize.word_tokenize(sentence) if word.isalnum() and word not in self.stopwords))

    def stem(self, word: Any):
        return self.stemmer.stem(word)


def summarize(text: str, sentence_count: int = 5, language: str = "english") -> str:
    from itertools import combinations
    from operator import itemgetter
    from distance import jaccard
    from networkx import Graph, pagerank

    processor = LanguageProcessor(language)
    sentence_list = processor.split_sentences(text)
    wordset_list = map(processor.extract_significant_words, sentence_list)
    stemsets = [{processor.stem(word) for word in wordset} for wordset in wordset_list]
    graph = Graph()
    pairs = combinations(enumerate(stemsets), 2)
    for (index_a, stems_a), (index_b, stems_b) in pairs:
        if stems_a and stems_b:
            similarity = 1 - jaccard(stems_a, stems_b)
            if similarity > 0:
                graph.add_edge(index_a, index_b, weight=similarity)
    ranked_sentence_indexes = list(pagerank(graph).items())
    if ranked_sentence_indexes:
        sentences_by_rank = sorted(ranked_sentence_indexes, key=itemgetter(1), reverse=True)
        best_sentences = map(itemgetter(0), sentences_by_rank[:sentence_count])
        best_sentences_in_order = sorted(best_sentences)
    else:
        best_sentences_in_order = range(min(sentence_count, len(sentence_list)))
    return " ".join((sentence_list[index] for index in best_sentences_in_order))


def summarize_file(input_path: Path, sentence_count: int = 5, language: str = "english") -> Path:
    src = Path(input_path)
    if not src.is_file():
        raise FileNotFoundError(f"Input file not found: {src}")

    text = src.read_text(encoding="utf-8")
    summary = summarize(text, sentence_count=sentence_count, language=language)

    dst = src.with_name(f"{src.stem}_summary{src.suffix}")
    dst.write_text(summary, encoding="utf-8")
    return dst


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Usage: python summarize_file.py <input_file> [sentence_count] [language]")

    path = sys.argv[1]
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    lang = sys.argv[3] if len(sys.argv) > 3 else "english"

    out = summarize_file(path, count, lang)
    print(f"Summary saved to: {out}")
