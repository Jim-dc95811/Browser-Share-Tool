import copy
import unittest
from unittest.mock import patch
from firewall_preflight import classify, local_scope, scopes, rule_name, inspect, allow_approved, covers_port

IP="192.168.10.22"
EXE=r"C:\The Screen Transporter\system\python\pythonw.exe"
BASE={"ip":IP,"prefix":24,"alias":"Ethernet","profile":"Private","enabled":"True","inbound":"NotConfigured","localrules":"NotConfigured","rules":[]}
def rule(**kw):
    r={"program":EXE,"enabled":"True","action":"Allow","profile":"Private","protocol":"TCP",
       "localport":["8834"],"local":[IP],"remote":["192.168.10.0/24"],"interface":["Ethernet"],"service":"Any","edge":"Block"}
    r.update(kw);return r
class FirewallTests(unittest.TestCase):
    def check(self,**kw):
        data=copy.deepcopy(BASE);data.update(kw);return classify(IP,EXE,data)
    def test_local_and_scope(self):
        with patch("firewall_preflight._ps") as ps:
            self.assertFalse(inspect("127.0.0.1")["can_add"]);ps.assert_not_called()
        self.assertEqual(local_scope(IP,24),"192.168.10.0/24")
        self.assertEqual(scopes("192.168.10.0/24, 10.1.2.3"),["10.1.2.3/32","192.168.10.0/24"])
        for v in ("Any","0.0.0.0/0","8.8.8.8","192.168.10.3/24","10.0.0.0/7","::1",""):
            with self.assertRaises(ValueError):scopes(v)
    def test_missing_stale_scope(self):
        self.assertTrue(self.check()["can_add"])
        data=self.check(rules=[rule(program=r"C:\old\system\python\pythonw.exe")])
        self.assertEqual(data["stale"],1);self.assertTrue(data["can_add"])
        self.assertTrue(self.check(rules=[rule(enabled="False")])["can_add"])
    def test_scoped_and_broad(self):
        self.assertEqual(self.check(rules=[rule()])["exact"],1)
        for kw in (dict(remote=["Any"]),dict(profile="Any"),dict(localport=["Any"]),dict(interface=["Any"])):
            i=self.check(rules=[rule(**kw)])
            self.assertFalse(i["can_add"]);self.assertEqual(i["exact"],0)
    def test_public_managed_disabled_block(self):
        for kw in (dict(profile="Public"),dict(profile="Domain"),dict(enabled="False"),
                   dict(inbound="False"),dict(localrules="False"),dict(rules=[rule(action="Block")])):
            self.assertFalse(self.check(**kw)["can_add"])
    def test_protocol_and_port(self):
        self.assertTrue(covers_port(rule(localport=["8800-8900"])))
        self.assertFalse(covers_port(rule(protocol="UDP")))
        self.assertFalse(covers_port(rule(localport=["443"])))
    def test_recheck_before_elevation(self):
        info=self.check()
        with patch("firewall_preflight.inspect",return_value=dict(info,can_add=False)),patch("firewall_preflight._ps") as ps:
            with self.assertRaises(RuntimeError):allow_approved(info,[info["scope"]])
            ps.assert_not_called()
        self.assertNotEqual(rule_name(EXE,IP,"Ethernet",["10.0.0.0/8"]),rule_name(EXE,IP,"Ethernet",["192.168.10.0/24"]))
    def test_approved_parameters_and_reinspection(self):
        info=self.check()
        with patch("firewall_preflight.inspect",side_effect=[info,dict(info,can_add=False)]) as scan, patch("firewall_preflight._ps",return_value="") as ps:
            answer=allow_approved(info,[info["scope"]])
            self.assertFalse(answer["can_add"]);self.assertEqual(scan.call_count,2)
            body,args=ps.call_args.args[:2]
            self.assertIn("-Verb RunAs",body);self.assertIn("command",args)
            import base64
            inner=base64.b64decode(args["command"]).decode("utf-16-le")
            for token in ("-Profile Private","-LocalPort 8834","-EdgeTraversalPolicy Block","-RemoteAddress","-InterfaceAlias","-Program"):
                self.assertIn(token,inner)
            self.assertNotIn("Set-NetFirewallProfile",inner)
if __name__=="__main__":unittest.main(verbosity=2)
