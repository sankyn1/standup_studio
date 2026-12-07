import os, unittest

from fastapi.testclient import TestClient

import app as web_app
from studio import character, maker
from tests.figures import figure, png
from tests.test_maker import Base


class Api(Base):
    def setUp(self):
        super().setUp()
        self.old_chars = character.CHAR_DIR
        character.CHAR_DIR = maker.CHAR_DIR
        self.client = TestClient(web_app.app)

    def tearDown(self):
        character.CHAR_DIR = self.old_chars
        super().tearDown()

    def upload(self, draft_id, expr, data):
        return self.client.put(f"/api/maker/drafts/{draft_id}/images/{expr}", files={"image": ("a.png", data)})

    def test_make_a_character(self):
        c = self.client
        info = c.get("/api/maker/info").json()
        self.assertEqual(len(info["expressions"]), 11)
        draft = c.post("/api/maker/drafts", json={"name": "Chacha"}).json()
        url = "/api/maker/drafts/" + draft["id"]
        self.assertEqual(self.upload(draft["id"], "deadpan", png(figure())).status_code, 200)
        d = self.upload(draft["id"], "angry", png(figure(mood=8))).json()
        self.assertIn("mouth", d["effective"]["angry"])
        self.assertEqual(c.get(url + "/images/angry").headers["content-type"], "image/png")
        self.assertEqual(c.get(url + "/preview/angry").headers["content-type"], "image/png")
        marks = d["effective"]["angry"]
        self.assertEqual(c.put(url + "/marks/angry", json={"marks": marks}).status_code, 200)
        self.assertEqual(c.patch(url, json={"mouth_open": 30}).json()["mouth_open"], 30)
        self.assertEqual(c.post(url + "/save").json(), {"id": "chacha"})
        self.assertIn("chacha", character.list_characters())
        self.assertEqual(c.get(url).status_code, 404)

    def test_bad_requests(self):
        c = self.client
        self.assertEqual(c.get("/api/maker/drafts/nope").status_code, 404)
        self.assertEqual(c.get("/api/maker/drafts/" + "0" * 32).status_code, 404)
        draft = c.post("/api/maker/drafts", json={}).json()
        self.assertEqual(self.upload(draft["id"], "bogus", png(figure())).status_code, 400)
        self.assertEqual(self.upload(draft["id"], "deadpan", b"x" * (20 * 1024 * 1024 + 1)).status_code, 400)
        self.assertEqual(c.get(f"/api/maker/drafts/{draft['id']}/images/..%5C..%5Cdraft").status_code, 404)
        self.assertEqual(c.post("/api/maker/drafts", json={"source": "..\\x"}).status_code, 404)
        self.assertEqual(c.delete("/api/maker/drafts/" + draft["id"]).status_code, 200)


if __name__ == "__main__":
    unittest.main()
