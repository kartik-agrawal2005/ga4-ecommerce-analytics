import unittest
import duckdb
from run import analyze
from datetime import datetime, timezone


class MetricsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db = duckdb.connect()
        db.execute(
            "CREATE TABLE raw_events(event_date VARCHAR,ts BIGINT,ev VARCHAR,uid VARCHAR,sid VARCHAR,device VARCHAR,src VARCHAR,med VARCHAR,tx VARCHAR,alt_tx VARCHAR)"
        )

        def event(user, sid, step, sec, tx=None, day="2020-11-03"):
            at = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
            db.execute(
                "INSERT INTO raw_events VALUES (?,?,?,?,?,?,?,?,?,?)",
                [
                    day.replace("-", ""),
                    int(at.timestamp() + sec) * 10**6,
                    step,
                    user,
                    sid,
                    "mobile",
                    "google",
                    "organic",
                    tx,
                    None,
                ],
            )

        for i, e in enumerate(
            ["view_item", "add_to_cart", "begin_checkout", "purchase"]
        ):
            event("A", "1", e, i, "T" if i == 3 else None)
        event("A", "1", "purchase", 9, "T")
        event("A", "2", "page_view", 1, day="2020-11-10")
        event("A", "2", "purchase", 2, "T2", day="2020-11-10")
        event("B", "1", "add_to_cart", 1)
        event("B", "1", "view_item", 2)
        event("B", "2", "add_to_cart", 3)
        event("C", "1", "view_item", 2)
        event("C", "1", "add_to_cart", 2)
        event(None, "1", "page_view", 0)
        event("D", "1", "purchase", 3, "(not set)", "2021-01-29")
        cls.f, cls.c, cls.q = analyze(db)
        db.close()

    def test_strict_order_and_session_boundary(self):
        self.assertEqual(
            self.f[["views", "carts", "checkouts", "completions"]].sum().tolist(),
            [3, 1, 1, 1],
        )
        self.assertEqual(self.q["tied_steps"], 1)

    def test_unknown_and_repeated_orders(self):
        self.assertEqual(self.q["retained_orders"], 3)
        self.assertEqual(self.q["missing_order_ids"], 1)
        self.assertEqual(self.q["excluded_rows"], 1)

    def test_week_boundaries(self):
        self.assertEqual(self.c.buyers.tolist(), [1, 1, 1, 1])
        self.assertEqual(self.c.repeaters.tolist(), [1, 0, 0, 0])
        self.assertEqual(self.c.visitors.tolist(), [1, 0, 0, 0])
