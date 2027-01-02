"""Small artificial unit tests. These cases are excluded from the reported data."""
import unittest
from audit import classify, info

auth = ["find_user_id_by_email",1,None,0]
read = ["get_order_details",1,1,1]
write = ["cancel_pending_order",1,1,1]


def episode(turns, **kwargs):
    r={"domain":"retail","config":"trial","task":"sample","turns":turns,
       "reward":1,"db":1,"request_class":0,"record_class":0}
    return classify(dict(r,**kwargs))


class AuditTest(unittest.TestCase):
    def test_hidden_boundaries(self):
        a=episode([[auth],[read],[write]])
        b=episode([[auth,read],[write]])
        table=info([a,b])
        self.assertEqual([table[k] for k in ("mixed","errors","count_errors","name_errors",
                                            "record_errors","width_errors")],[1,1,1,1,1,0])
        self.assertEqual((a["preauth"],b["preauth"]),(0,1))

    def test_missing_reply_and_status(self):
        error=["get_order_details",0,1,0]
        another=["get_order_details",1,2,1]
        r=episode([[auth],[another],[error,write]])
        self.assertEqual((r["two_ok"],r["batch"],r["no_status"],r["write_batch"]),(0,1,1,1))
        self.assertEqual(episode([[auth],[read,write]])["no_status"],1)

    def test_distinct_configurations(self):
        a=episode([[auth],[read]])
        b=episode([[auth,read]],config="other")
        self.assertEqual(info([a,b])["errors"],0)

    def test_exclusions_and_ties(self):
        a=episode([[auth],[read]])
        b=episode([[auth,read]])
        missing={"end":"infrastructure_error"}
        failed=episode([[auth,read]],reward=0)
        data=info([a,a,b,b,missing,failed])
        self.assertEqual([data[k] for k in ("slots","scored","successes","mixed","errors")],[6,5,4,1,2])

    def test_no_tools(self):
        d=episode([])
        self.assertEqual((d["batch"],d["read"],d["write_batch"],d["count"]),(0,0,0,0))


if __name__ == "__main__":
    unittest.main()
