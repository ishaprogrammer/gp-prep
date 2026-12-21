import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from app.controllers import david
from app.main import app


class DavidTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.user = {"username": "study-test"}
        user = patch.object(david, "current_student", return_value=self.user)
        self.account = user.start()
        self.addCleanup(user.stop)
        key = patch.object(david, "KEY", "test-only")
        key.start()
        self.addCleanup(key.stop)

    def ask(self, query):
        return self.client.post("/api/david", json={"query": query})

    def test_login_scope_and_quick_topics(self):
        with patch.object(david, "search_claude") as live:
            self.account.return_value = None
            self.assertEqual(self.ask("vertigo").status_code, 401)
            self.account.return_value = self.user
            for topic in ("Vertigo", "migraine", "AKT testicular torsion", "KFP urinary symptoms in men"):
                response = self.ask(topic)
                self.assertTrue(response.json()["links"])
                self.assertEqual(response.headers["cache-control"], "no-store")
            self.assertEqual(self.ask("x"*241).status_code, 422)
            for topic in ("my patient", "a@example.com", "https://example.org"):
                self.assertEqual(self.ask(topic).status_code, 400)
            for topic in ("NHS guidelines", "uk asthma guidance", "hello"):
                self.assertEqual(self.ask(topic).json()["links"], [])
            live.assert_not_awaited()

    def test_citation_and_host_required(self):
        valid = "https://www.racgp.org.au/clinical-resources/test"
        urls = [valid, "https://www.racgp.org.au.invalid/test", "https://bad@racgp.org.au/test",
                "https://racgp.org.au/redirect?url=evil", "http://www.racgp.org.au/test",
                "https://other.org.au/test", "https://www.racgp.org.au/uncited"]
        results = [{"type":"web_search_result", "title":"Title", "url":url} for url in urls]
        cited = urls[:-1] + [valid, "https://www.racgp.org.au/fabricated"]
        citations = [{"type":"web_search_result_location", "url":url} for url in cited]
        blocks = [{"type":"web_search_tool_result", "content":results},
                  {"type":"text", "text":"Never show this text", "citations":citations}]
        response = httpx.Response(200, json={"content":blocks}, request=httpx.Request("POST","https://example.org"))
        with patch.object(httpx.AsyncClient, "post", new_callable=AsyncMock, return_value=response) as post:
            r = self.ask("AKT asthma resources")
            self.assertEqual([item["url"] for item in r.json()["links"]], [valid])
            self.assertNotIn("Never show", r.text)
            payload = post.await_args.kwargs["json"]
            self.assertEqual(payload["system"], david.PROMPT)
            self.assertEqual(set(payload["tools"][0]["allowed_domains"]), set(david.PUBLISHERS))

    def test_subject_queries(self):
        for query in ("Find me resources for respiratory", "Respiratory", "resporatory"):
            expanded = david.study_query(query)
            self.assertIn("respiratory health", expanded)
            self.assertIn("RACGP curriculum", expanded)
        self.assertIn("RACGP curriculum", david.study_query("Find me study resources for neurology"))
        specific = "Find me resources for respiratory infections in children"
        self.assertEqual(david.study_query(specific), specific)

    def test_respiratory_reading_is_scoped_to_the_broad_subject(self):
        with patch.object(david, "search_claude", return_value=(david.EMPTY, [])):
            links = self.ask("Find me resources for respiratory").json()["links"]
            self.assertEqual(len(links), 2)
            self.assertFalse(self.ask("respiratory infections in children").json()["links"])
        with patch.object(david, "search_claude", return_value=(david.SCOPE, [])):
            self.assertFalse(self.ask("Respiratory").json()["links"])

    def test_failed_followup_preserves_only_verified_links(self):
        url = "https://www.racgp.org.au/clinical-resources/test"
        error = {"type": "web_search_tool_result", "content": {
            "type": "web_search_tool_result_error", "error_code": "max_uses_exceeded"}}
        results = {"type": "web_search_tool_result", "content": [
            {"type": "web_search_result", "url": url, "title": "Respiratory health"}]}
        text = {"type": "text", "text": "Respiratory health", "citations": [
            {"type": "web_search_result_location", "url": url}]}
        response = httpx.Response(200, json={"content": [results, error, text]},
                                  request=httpx.Request("POST", "https://example.org"))
        with patch.object(httpx.AsyncClient, "post", return_value=response) as post:
            r = self.ask("Find me resources for respiratory")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["links"][0]["url"], url)
            payload = post.await_args.kwargs["json"]
            self.assertIn("respiratory health", payload["messages"][0]["content"])
            self.assertEqual(payload["tools"][0]["max_uses"], 2)
        with self.assertRaises(ValueError):
            david.cited_links([results, error])
        self.assertEqual(david.cited_links([results, text, error, {"type":"text","text":"OUT_OF_SCOPE"}]),
                         (david.SCOPE, []))

    def test_errors_and_limits(self):
        with patch.object(httpx.AsyncClient, "post", side_effect=httpx.ReadTimeout("private value")):
            r = self.ask("Asthma")
            self.assertEqual(r.status_code, 503)
            self.assertNotIn("private value", r.text)
        with patch.object(david, "search_claude", return_value=(david.SCOPE, [])):
            for _ in range(5):
                self.assertEqual(self.ask("write a poem").status_code, 200)
            self.assertEqual(self.ask("another search").status_code, 429)
            self.assertTrue(self.ask("vertigo").json()["links"])

    def test_missing_key(self):
        with patch.object(david, "KEY", None):
            self.assertEqual(self.ask("asthma").status_code, 503)
            self.assertTrue(self.ask("vertigo").json()["links"])
