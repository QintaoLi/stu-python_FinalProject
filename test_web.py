"""用实际模型检查网页接口。先运行 python gallery.py --local。"""
import base64
import json
import unittest
from fastapi.testclient import TestClient
from app import app, ROOT


class WebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # TestClient 在进程内调用 FastAPI，无需先启动网页服务。整组测试共用一次模型加载。
        cls.client = TestClient(app).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    # 各检索方向都应返回降序分数和可解码的 PNG 图表。默认接口返回 3 条，网页可显式传入 k。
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



    def test_ui_and_filters(self):
        self.assertIn("图文联合", self.client.get("/").text)
        self.assertIn("/search", self.client.get("/ui.js").text)
        options = self.client.get("/filters").json()
        self.assertEqual(len(options["topic"]), 8)
        self.assertEqual(len(options["section"]), 24)
        self.assertIn("未知", options["year"])
        result = self.client.post("/search", data={"text": "a surfer riding a wave", "k": 5}).json()
        first = result["matches"][0]
        # 使用实际首条记录的字段，确保这组筛选条件至少能命中一条记录。
        args = {key: first[key] for key in ("topic", "section", "year")}
        filtered = self.client.post("/search", data=dict(args, text="a surfer riding a wave")).json()
        self.assertGreaterEqual(filtered["count"], 1)
        self.assertLess(filtered["count"], result["count"])
        self.assertEqual(first["id"], filtered["matches"][0]["id"])
        for row in filtered["matches"]:
            self.assertTrue(all(row[k] == v for k, v in args.items()))
        self.assertEqual(sum(filtered["histogram"]["counts"]), filtered["count"])
        self.assertEqual(self.client.post("/search", data={"text":"test","year":"0000"}).status_code, 400)
        none = self.client.post("/search", data={"text":"test","topic":"sports","section":"Food"})
        self.assertEqual(none.status_code, 409)

    def test_combined_search(self):
        panda = json.loads((ROOT/"demo_data/cases.json").read_text(encoding="utf8"))["gallery"][7]
        number = panda["full_gallery_index"] + 1
        photo = (ROOT/"demo_data"/panda["image"]).read_bytes()
        def run(args, files=None):
            response = self.client.post("/search", data=args, files=files)
            data = self.check_result(response)
            self.assertAlmostEqual(data["stats"]["norm"], 1, places=5)
            self.assertEqual(data["stats"]["shape"], [1,512])
            self.assertAlmostEqual(max(data["overview"]["peaks"]), data["matches"][0]["score"])
            return data

        by_text = run({"text":"a panda"})
        by_image = run({"mode":"i2i"}, {"image":("panda.jpg",photo)})
        self.assertEqual(by_image["matches"][0]["id"], number)
        similar = run({"mode":"i2i","source_id":number})
        self.assertEqual(similar["count"], by_image["count"]-1)
        self.assertNotIn(number,[r["id"] for r in similar["matches"]])
        # 联合检索的两个端点应与纯文本、纯图片结果一致。中间权重同时使用两种输入。
        for weight, expected in ((0,by_text),(1,by_image),(.5,None)):
            joint = run({"mode":"joint","weight":weight,"text":"a panda"},
                        {"image":("panda.jpg",photo)})
            if expected:
                self.assertEqual(joint["matches"],expected["matches"])
            else:
                self.assertEqual(len(joint["stats"]["inputs"]),2)
        self.assertEqual(self.client.post("/search",data={"mode":"joint","text":"a panda"}).status_code,400)
        self.assertEqual(self.client.post("/search",data={"mode":"i2i","source_id":20001}).status_code,404)
        self.assertEqual(self.client.post("/search",data={"mode":"joint","weight":1.2}).status_code,422)



class FeatureTest(unittest.TestCase):
    def test_cache_refresh(self):
        """独立临时库验证写入后重新加载，绝不修改已有索引。"""
        import sqlite3
        import tempfile
        from contextlib import closing
        from pathlib import Path
        from unittest.mock import patch
        import numpy as np
        from features import FeatureStore

        row = dict(article_id="one", topic="sports", section="Sports", published_at="")
        with tempfile.TemporaryDirectory(dir=ROOT/"gallery") as temp, patch("features.records", return_value=[row]):
            path = Path(temp)/"sample.db"
            with closing(sqlite3.connect(path)) as writer, closing(FeatureStore(path)) as store:
                writer.execute("CREATE TABLE gallery(id, article_id, img_feature, text_feature)")
                writer.execute("INSERT INTO gallery VALUES(1,'one',NULL,NULL)")
                writer.commit()
                before = store.snapshot()
                self.assertIs(before, store.snapshot())
                self.assertFalse(before["image_mask"][0])
                unit = np.eye(1,512,dtype="<f4").tobytes()
                writer.execute("UPDATE gallery SET img_feature=?", (unit,))
                writer.commit()
                after = store.snapshot()
                self.assertTrue(after["image_mask"][0])
                self.assertFalse(before["image_mask"][0])
                self.assertIs(after, store.snapshot())

    def test_stable_ranks(self):
        import numpy as np
        from features import rank_scores
        from evaluate import paired_ranks
        vectors = np.array([[1.,0.],[1.,0.],[0.,1.]])
        np.testing.assert_array_equal(paired_ranks(vectors, vectors, batch=2), [1,2,1])
        np.testing.assert_array_equal(rank_scores(np.array([.1,.2,.2]), 3), [1,2,0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
