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

    def ask(self, query, conversation=None):
        return self.client.post("/api/david", json={"query": query, "conversation": conversation})

    def test_greetings_work_without_search(self):
        with patch.object(david, "KEY", None), patch.object(david, "search_claude") as live:
            for text in ("Hey David!", "hi", "Hello!", "How are you?", "Thanks!", "bye"):
                reply = self.ask(text).json()
                self.assertTrue(reply["message"])
                self.assertNotIn(reply["message"], (david.SCOPE, david.EMPTY))
                self.assertEqual(reply["links"], [])
            live.assert_not_awaited()

    def test_capabilities_after_informal_greeting(self):
        with patch.object(david, "KEY", None), patch.object(david, "search_claude") as live:
            chat = self.ask("hii").json()["conversation"]
            for text in ("what can you do for me ?", "How can u help?", "David, what can you help me with?",
                         "What are your capabilities?", "Hey David what can you do?"):
                answer = self.ask(text, chat).json()
                self.assertIn("AKT", answer["message"])
                self.assertIn("everyday", answer["message"])
                self.assertEqual(answer["links"], [])
            live.assert_not_awaited()

    def test_professional_general_replies(self):
        examples = [
            ("Can you help me write an email?", "Of course. Who are you writing to?"),
            ("What is the capital of India?", "CHAT: New Delhi."),
            ("Can you help me manage my time?", "Chat — Set aside 2 hours for revision."),
            ("How should I get started?", "Study in **short** sessions."),
        ]
        for query, text in examples:
            response = httpx.Response(200, json={"content": [{"type":"text", "text":text}]},
                                      request=httpx.Request("POST","https://example.org"))
            with patch.object(httpx.AsyncClient, "post", return_value=response):
                reply = self.ask(query).json()
                self.assertEqual(reply["message"], text.removeprefix("CHAT: ").removeprefix("Chat — ").replace("**", ""))
                self.assertEqual(reply["links"], [])

    def test_website_help(self):
        with patch.object(david, "KEY", None):
            self.assertIn("Save plan", self.ask("How do I save an exam here?").json()["message"])
            self.assertIn("Sydney time", self.ask("How do I schedule a paper?").json()["message"])

    def test_chat_context_is_bounded_and_separate(self):
        initial = self.ask("Vertigo").json()
        token = initial["conversation"]
        self.assertIn("Epley", initial["message"])
        with patch.object(david, "search_claude", return_value=("Let's go over it.", [])) as live:
            self.ask("Explain the second one", token)
            history = live.await_args.args[1]
            self.assertIn("2. Australian Prescriber", history[-1]["content"])
            self.ask("What next?")
            self.assertEqual(live.await_args.args[1], [])
            for _ in range(4):
                self.ask("thanks", token)
            self.ask("What next?", token)
            self.assertEqual(len(live.await_args.args[1]), 6)
            self.account.return_value = {"username": "someone-else"}
            self.ask("What next?", token)
            self.assertEqual(live.await_args.args[1], [])

    def test_conversation_and_study_response_formats(self):
        def say(text, citations=None):
            return {"type":"text", "text":text, "citations":citations}
        reply = "Long shift? Try a five-minute review."
        self.assertEqual(david.cited_links([say("CHAT " + reply)]), (reply, []))
        self.assertEqual(david.cited_links([say("STUDY No evidence")]), (david.EMPTY, []))
        self.assertEqual(david.cited_links([say("CHAT Visit https://example.com")]), (david.CLARIFY, []))
        self.assertEqual(david.cited_links([say("NO_MATCH")]), (david.CLARIFY, []))
        self.assertEqual(david.cited_links([{"type":"web_search_tool_result","content":[]},say("NO_MATCH")]),
                         (david.EMPTY, []))
        url = "https://www.racgp.org.au/clinical-resources/test"
        results = {"type":"web_search_tool_result","content":[
            {"type":"web_search_result","url":url,"title":"Guide"}]}
        cite = {"type":"web_search_result_location","url":url}
        blocks = [say("Looking up resources"), results, say("STUDY The guide "), say("covers vertigo.", [cite])]
        message, links = david.cited_links(blocks)
        self.assertEqual(message, "The guide covers vertigo.")
        self.assertEqual(links[0]["url"], url)
        long_reply = [*blocks, say(" " + "An extra sentence. " * 40)]
        message, links = david.cited_links(long_reply)
        self.assertTrue(message.startswith("The guide covers vertigo."))
        self.assertTrue(message.endswith("."))
        self.assertLessEqual(len(message), 540)
        self.assertEqual(links[0]["url"], url)
        detailed = [*blocks, say(" Always lasts 24 hours.", [cite])]
        self.assertEqual(david.cited_links(detailed)[0], "The guide covers vertigo.")
        message, _ = david.cited_links([say("CHAT The exam will cover this topic.")])
        self.assertNotIn("will cover", message)
        for text, refs in [("CHAT Wrong mode", [cite]), ("STUDY Unverified claim", [cite, dict(cite,url="https://other.com")]),
                           ("STUDY Always lasts 24 hours", [cite])]:
            message, links = david.cited_links([results, say(text, refs)])
            self.assertNotIn(text.split(" ",1)[1], message)
            self.assertEqual(links[0]["url"], url)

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
