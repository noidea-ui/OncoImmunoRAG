"""Exercise production tokenizer on long synthetic input with no FDA access."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import nltk
from nltk.tokenize import PunktSentenceTokenizer
from audit_ingestion_pdf_pages import fixture
from replay_pdf_page_provenance import check

def main():
    assert "the" in nltk.corpus.stopwords.words("english")
    assert len(nltk.tokenize.sent_tokenize("First sentence. Second sentence.")) == 2
    calls = []
    baseline = PunktSentenceTokenizer.span_tokenize
    def spy(self, text, *args, **kwargs):
        calls.append(len(text))
        return baseline(self, text, *args, **kwargs)
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "long-fixture.pdf"
        fixture(path, long_text=True)
        with patch.object(PunktSentenceTokenizer, "span_tokenize", new=spy):
            check(path, ["41", "44"])
    assert calls and max(calls) > 1024, calls
    print("synthetic_actual_punkt_calls", len(calls), "max_chars", max(calls))

if __name__ == "__main__":
    main()
