"""用实际模型检查网页接口。先运行 python gallery.py --local。"""
import base64
import json
import unittest
from fastapi.testclient import TestClient
from app import app, ROOT


class WebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    def check_result(self, response):
        self.assertEqual(response.status_code, 200, response.text[:150])
        result = response.json()
        matches = result["matches"]
        self.assertEqual(len(matches), 3)
        scores = [m["score"] for m in matches]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(base64.b64decode(result["plot"]).startswith(b"\x89PNG"))
        return result

    def test_gallery(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        status = self.client.get("/status").json()
        self.assertEqual(status["total"], 20000)
        self.assertGreaterEqual(status["images"], 10)
        self.assertGreaterEqual(status["texts"], 10)

    def test_retrieval(self):
        demo = json.loads((ROOT / "demo_data/cases.json").read_text(encoding="utf8"))
        panda = demo["gallery"][7]
        result = self.check_result(self.client.post("/search", data={"text": "a panda"}))
        top = result["matches"][0]
        self.assertEqual(self.client.get(top["image"]).status_code, 200)
        # PPT 中的名次只适用于给定的十个候选；扩库后仍需重新排名。
        if result["count"] == 10:
            self.assertEqual(top["id"], panda["full_gallery_index"]+1)
            self.assertAlmostEqual(top["score"], .713, delta=.001)
        photo = (ROOT / "demo_data" / panda["image"]).read_bytes()
        result = self.check_result(self.client.post("/search", files={"image": ("p.jpg", photo)}))
        self.assertTrue(result["matches"][0]["headline"])
        if result["count"] == 10:
            self.assertAlmostEqual(result["matches"][0]["score"], .812, delta=.001)
        print("图片查询首项", result["matches"][0]["headline"], result["matches"][0]["score"])

    def test_bad_request(self):
        self.assertEqual(self.client.post("/search", data={"text": "  "}).status_code, 400)
        self.assertEqual(self.client.post("/search", files={"image": ("bad.jpg", b"bad")}).status_code, 400)
        self.assertEqual(self.client.get("/images/0").status_code, 404)


if __name__ == "__main__":
    unittest.main(verbosity=2)
