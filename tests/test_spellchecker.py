"""Unit and integration tests for the Spell Checker App."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.dictionary import FrequencyDictionary
from backend.main import app
from backend.metrics import (
    damerau_levenshtein_distance,
    jaro_winkler_similarity,
    levenshtein_distance,
    match_casing,
    normalized_similarity,
    score_candidate,
)
from backend.spellchecker import SpellCheckerEngine
from backend.tokenizer import tokenize_passage


class TestSimilarityMetrics(unittest.TestCase):
    def test_levenshtein_and_damerau_distances(self) -> None:
        self.assertEqual(levenshtein_distance("kitten", "sitting"), 3)
        self.assertEqual(levenshtein_distance("teh", "the"), 2)
        self.assertEqual(damerau_levenshtein_distance("teh", "the"), 1)
        self.assertEqual(damerau_levenshtein_distance("recieve", "receive"), 1)
        self.assertEqual(damerau_levenshtein_distance("same", "same"), 0)

    def test_normalized_similarity_and_jaro_winkler(self) -> None:
        self.assertAlmostEqual(normalized_similarity(1, 4, 4), 0.75)
        self.assertEqual(normalized_similarity(0, 5, 5), 1.0)
        self.assertGreater(
            jaro_winkler_similarity("receive", "recieve"),
            jaro_winkler_similarity("receive", "relieve"),
        )

    def test_match_casing(self) -> None:
        self.assertEqual(match_casing("Teh", "the"), "The")
        self.assertEqual(match_casing("TEH", "the"), "THE")
        self.assertEqual(match_casing("teh", "the"), "the")

    def test_ranking_prefers_closer_and_more_frequent_words(self) -> None:
        s_receive = score_candidate("recieve", "receive", 88_000_000, 23_000_000_000)
        s_relieve = score_candidate("recieve", "relieve", 12_000_000, 23_000_000_000)
        s_deceive = score_candidate("recieve", "deceive", 4_000_000, 23_000_000_000)
        self.assertGreater(s_receive.combined_score, s_relieve.combined_score)
        self.assertGreater(s_relieve.combined_score, s_deceive.combined_score)


class TestTokenizer(unittest.TestCase):
    def test_skips_urls_emails_numbers_and_acronyms(self) -> None:
        text = "Check https://example.com or email dev@example.org for API v2 and teh bug."
        tokens, total_words = tokenize_passage(text, ignore_uppercase=True, ignore_numbers=True)
        extracted = [t.text for t in tokens]
        self.assertNotIn("https://example.com", extracted)
        self.assertNotIn("dev@example.org", extracted)
        self.assertNotIn("API", extracted)
        self.assertNotIn("v2", extracted)
        self.assertIn("teh", extracted)
        self.assertGreaterEqual(total_words, 6)

    def test_preserves_exact_character_offsets(self) -> None:
        text = "Hello, wrld! Please fix teh typo."
        tokens, _ = tokenize_passage(text)
        for token in tokens:
            self.assertEqual(text[token.start : token.end], token.text)

    def test_splits_unrecognized_hyphenated_words(self) -> None:
        known = {"real", "time"}
        tokens, _ = tokenize_passage(
            "A real-tmie editor.",
            dictionary_contains=lambda w: w.lower() in known,
        )
        texts = [t.text for t in tokens]
        self.assertIn("tmie", texts)
        tmie_tok = next(t for t in tokens if t.text == "tmie")
        self.assertEqual("A real-tmie editor."[tmie_tok.start : tmie_tok.end], "tmie")


class TestSpellCheckerEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dictionary = FrequencyDictionary.from_word_freqs(
            {
                "the": 23_000_000_000,
                "ten": 150_000_000,
                "tea": 40_000_000,
                "receive": 88_000_000,
                "relieve": 12_000_000,
                "definitely": 15_900_000,
                "separate": 36_100_000,
                "accommodation": 10_000_000,
                "quick": 50_000_000,
                "fox": 20_000_000,
                "will": 300_000_000,
                "works": 90_000_000,
                "ignore": 25_000_000,
                "algorithm": 16_000_000,
                "user": 80_000_000,
            }
        )
        cls.engine = SpellCheckerEngine(cls.dictionary)

    def test_detects_and_ranks_common_typos(self) -> None:
        passage = "Teh quick fox will recieve seperate accomodation definately."
        result = self.engine.check_passage(passage)
        self.assertEqual(result.misspelled_count, 5)

        top_by_typo = {
            issue["word"]: issue["suggestions"][0]["word"] for issue in result.issues
        }
        self.assertEqual(top_by_typo["Teh"], "The")
        self.assertEqual(top_by_typo["recieve"], "receive")
        self.assertEqual(top_by_typo["seperate"], "separate")
        self.assertEqual(top_by_typo["accomodation"], "accommodation")
        self.assertEqual(top_by_typo["definately"], "definitely")

    def test_possessive_stem_and_ignore_words(self) -> None:
        result = self.engine.check_passage(
            "The user's algorithm works, ignore teh.",
            ignored_words={"teh"},
        )
        self.assertEqual(result.misspelled_count, 0)
        self.assertEqual(result.accuracy_percent, 100.0)

    def test_custom_dictionary_add_and_remove(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            custom_file = Path(tmpdir) / "custom.json"
            d = FrequencyDictionary(
                dictionary_path=Path(tmpdir) / "missing.txt",
                custom_path=custom_file,
                include_supplemental=False,
            )
            d.add_custom_word("kubernetes")
            self.assertTrue(d.contains("Kubernetes"))
            self.assertIn("kubernetes", d.list_custom_words())

            d.remove_custom_word("kubernetes")
            self.assertFalse(d.contains("Kubernetes"))


class TestFastAPIEndpoints(unittest.TestCase):
    def test_api_check_suggest_and_custom_dict(self) -> None:
        with TestClient(app) as client:
            health = client.get("/api/health")
            self.assertEqual(health.status_code, 200)
            self.assertGreater(health.json()["dictionary_size"], 80_000)

            check_res = client.post(
                "/api/check",
                json={"text": "Please recieve teh update."},
            )
            self.assertEqual(check_res.status_code, 200)
            payload = check_res.json()
            self.assertEqual(payload["misspelled_count"], 2)
            self.assertEqual(payload["issues"][0]["suggestions"][0]["word"], "receive")
            self.assertEqual(payload["issues"][1]["suggestions"][0]["word"], "the")

            suggest_res = client.get("/api/suggest", params={"word": "definately"})
            self.assertEqual(suggest_res.status_code, 200)
            self.assertFalse(suggest_res.json()["is_valid"])
            self.assertEqual(
                suggest_res.json()["suggestions"][0]["word"], "definitely"
            )

            # Custom dictionary round-trip with cleanup
            add_res = client.post(
                "/api/dictionary/custom", json={"word": "zxqtestword"}
            )
            self.assertEqual(add_res.status_code, 200)
            self.assertIn("zxqtestword", add_res.json()["words"])

            recheck = client.post("/api/check", json={"text": "Using zxqtestword."})
            self.assertEqual(recheck.json()["misspelled_count"], 0)

            del_res = client.delete("/api/dictionary/custom/zxqtestword")
            self.assertEqual(del_res.status_code, 200)
            self.assertNotIn("zxqtestword", del_res.json()["words"])

            index_res = client.get("/")
            self.assertEqual(index_res.status_code, 200)
            self.assertIn("LexiCheck", index_res.text)
