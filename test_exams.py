import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import accounts, students
from app.controllers import exams, practice
from app.main import app


class ExamTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = patch.object(exams, "DB", Path(folder.name) / "papers.db")
        db.start()
        self.addCleanup(db.stop)
        # The tests use the first four sample questions, so their numbers stay fixed when more questions are added.
        first = {"DEMO-AKT-0001", "DEMO-AKT-0002", "DEMO-KFP-0001", "DEMO-KFP-0002"}
        self.bank = [q for q in exams.load_questions() if q["id"] in first]
        for module in (exams, practice):
            bank = patch.object(module, "load_questions", return_value=self.bank)
            bank.start()
            self.addCleanup(bank.stop)
        self.client = self.login("test-builder")
        s, t = list(dict.fromkeys(q["subject_id"] for q in self.bank))[:2]
        self.weights = {s: 50, t: 50}
        self.plan = dict(akt=2, kfp=2, minutes=2, weights=self.weights)

    def login(self, name):
        client = TestClient(app)
        with patch.object(accounts, "check_password", return_value=dict(username=name, name="Test", sample=False)):
            assert client.post("/login", data={"username": name, "password": "test"}).status_code == 200
        self.addCleanup(students._students.pop, name, None)
        self.addCleanup(students._sessions.pop, client.cookies[students.COOKIE], None)
        return client

    def create(self, **params):
        response = self.client.post("/exams", json={**self.plan, **params})
        self.assertEqual(response.status_code, 200, response.text)
        return "/exams/" + response.json()["id"]

    def test_schedule_and_expiry(self):
        due = int(time.time()) + 3600
        path = self.create(due=due)
        self.assertEqual(self.client.post(path+"/start").status_code, 409)
        other = self.login("test-other")
        self.assertEqual(other.post(path+"/start").status_code, 404)
        self.assertEqual(other.delete(path).status_code, 404)
        self.assertEqual(other.get(path).status_code, 404)
        self.assertIn("Available from", self.client.get("/exams").text)
        with patch.object(exams, "time") as clock:
            clock.time.return_value = due + 1
            self.assertEqual(self.client.post(path+"/start").status_code, 200)
            clock.time.return_value = due + 122
            self.assertEqual(self.client.post(path+"/answer",json=dict(question="late",choices=[],seconds=0)).status_code,409)
            self.assertIn("Exam review", self.client.get(path).text)
            self.assertIn("Unanswered <b>4</b>", self.client.get("/exams").text)

    def test_scorecard_and_partial_marks(self):
        path = self.create()
        self.client.post(path+"/start")
        self.assertNotIn('class="scorecard"', self.client.get(path).text)
        akt = [q for q in self.bank if q["exam"] == "AKT"]
        kfp = next(q for q in self.bank if q["exam"] == "KFP" and len(q["correct"]) == 4)
        wrong = next(k for k in akt[1]["options"] if k not in akt[1]["correct"])
        for q, choices in [(akt[0], akt[0]["correct"]), (akt[1], [wrong]), (kfp, kfp["correct"][:2])]:
            r = self.client.post(path+"/answer", json=dict(question=q["id"], choices=choices, seconds=3))
            self.assertEqual(r.status_code, 200)
        self.client.post(path+"/finish")
        for page in ("/exams", path):
            html = self.client.get(page).text
            self.assertIn("1.5 / 4 marks", html)
            self.assertIn("Score · 38%", html)
            self.assertIn("KFP</strong><span>0.5 / 2", html)
            for label in ("Correct", "Partial", "Incorrect", "Unanswered"):
                self.assertIn(label+" <b>1</b>", html)
        self.assertNotIn('class="scorecard"', self.login("other").get("/exams").text)

        # Reconstruct the breakdown for papers submitted before scorecards existed.
        user = students._students["test-builder"]
        with exams.database() as db:
            paper = exams.read(db, user, path.split("/")[-1])
            del paper["result"], paper["finished_at"]
            exams.save(db, user, paper)
        for page in ("/exams", path):
            self.assertIn("1.5 / 4 marks", self.client.get(page).text)
        self.assertEqual(len(user["entries"]), 4)

    def test_attempt(self):
        path = self.create()
        user = students._students["test-builder"]
        for _ in range(2):
            self.assertEqual(self.client.post(path+"/start").status_code, 200)
        self.assertEqual(user["credits"],94)
        self.assertEqual(self.client.delete(path).status_code,409)
        for q in self.bank:
            result = self.client.post(path+"/answer",json=dict(question=q["id"], choices=q["correct"],seconds=10))
            self.assertEqual(result.status_code,200)
        html = self.client.get(path).text
        self.assertNotIn("Clues in this case",html)
        self.assertIn("checked",html)
        for _ in range(2):
            self.assertEqual(self.client.post(path+"/finish").status_code,200)
        self.assertEqual(len(user["entries"]),4)
        self.assertIn("Score · 100%",self.client.get(path).text)

    def test_plans(self):
        for a,k in [(150,0),(0,70)]:
            path = self.create(akt=a,kfp=k)
            self.assertEqual(self.client.post(path+"/start").status_code,409)
            self.assertEqual(self.client.delete(path).status_code,200)
        invalid = dict(self.plan, weights={next(iter(self.weights)):10})
        self.assertEqual(self.client.post("/exams",json=invalid).status_code,422)
        self.assertEqual(self.client.post("/exams",json=dict(self.plan,due=1)).status_code,422)
        for a,k in [(2,0),(0,2),(1,1),(1,2),(2,2)]:
            result, ids = exams.allocate(exams.Plan(**dict(self.plan,akt=a,kfp=k)),self.bank)
            self.assertEqual(len(set(ids)),a+k)
            self.assertEqual(sum(q["exam"]=="AKT" for q in self.bank if q["id"] in ids),a)
            self.assertEqual(result["cost"],a+2*k)

    def test_full_bank(self):
        ids=list(self.weights)
        bank=[dict(id=f"{s}-{fmt}-{i}",subject_id=s,exam=fmt) for s in ids for fmt in ("AKT","KFP") for i in range(150)]
        for a,k in [(150,0),(0,70),(75,25)]:
            plan=exams.Plan(akt=a,kfp=k,minutes=240,weights={ids[0]:10,ids[1]:90})
            result, questions=exams.allocate(plan,bank)
            self.assertEqual(result["counts"][ids[0]],(a+k)//10)
            self.assertEqual(len(set(questions)),a+k)


    def test_large_quick_quizzes(self):
        from app.quick import sample, options
        from app.credits import price
        bank = [dict(id=f"{fmt}-{i}", exam=fmt) for fmt in ("AKT", "KFP") for i in range(1000)]
        for mode, akt, cost in [("akt", 10, 10), ("kfp", 0, 20), ("both", 5, 15)]:
            items = sample(bank, mode)
            self.assertEqual(len({q["id"] for q in items}), 10)
            self.assertEqual(sum(q["exam"] == "AKT" for q in items), akt)
            self.assertEqual(price(items)["total"], cost)
            self.assertEqual(options(bank)[mode]["cost"], cost)
        self.assertEqual(len(sample(bank[998:], "both")), 10)
        self.assertEqual(len(sample(self.bank, "both")), 4)

    def test_quick_reload(self):
        r = self.client.post("/practice/all/both/start")
        self.assertEqual(r.status_code, 200)
        user = students._students["test-builder"]
        saved = next(iter(user["open_quizzes"].values()))["ids"]
        for html in (r.text, self.client.get(str(r.url)).text):
            positions = [html.index(f'data-id="{key}"') for key in saved]
            self.assertEqual(positions, sorted(positions))
        self.assertEqual(user["credits"],94)

    def test_sydney_dates(self):
        for date, zone in [("2030-01-20T15:30","AEDT"),("2030-07-20T15:30","AEST")]:
            r = self.client.post("/exams/preview",json=dict(self.plan,due=date))
            self.assertIn("03:30 PM "+zone, r.json()["display"])
        for date in ["2030-10-06T02:15","2030-04-07T02:15"]:
            r = self.client.post("/exams/preview",json=dict(self.plan,due=date))
            self.assertEqual(r.status_code,422)

    def test_quick_navigation(self):
        dashboard = self.client.get("/dashboard").text
        self.assertNotIn("quick-options", dashboard)
        self.assertNotIn("exam-plan", dashboard)
        self.assertIn('href="/quick-quiz"', dashboard)
        self.assertIn('href="/exams"', dashboard)
        self.assertEqual(TestClient(app).get("/quick-quiz", follow_redirects=False).status_code, 303)
        page = self.client.get("/quick-quiz").text
        for mode in ("akt", "kfp", "both"):
            self.assertIn(f'href="/practice/all/{mode}"', page)
