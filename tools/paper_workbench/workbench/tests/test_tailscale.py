"""Exercise the Serve configuration contract using the recorded CLI response format."""
import json
import subprocess
import unittest
from unittest.mock import patch

from workbench.tailscale_access import setup


class TailscaleServe(unittest.TestCase):
    def probe(self, serve_config):
        host='reader.test.ts.net'
        status={'BackendState':'Running','Self':{'DNSName':host+'.'}}
        def cli(args, **kwargs):
            response=status if args[1]=='status' else serve_config if args[1:3]==['serve','status'] else {}
            return subprocess.CompletedProcess(args,0,json.dumps(response),'')
        with patch('workbench.tailscale_access.shutil.which',return_value='/usr/bin/true'), \
             patch('workbench.tailscale_access.subprocess.run',side_effect=cli) as run, patch('builtins.print'):
            url=setup({'workbench_passwordless':True,'tailscale_port':8768},8767)
        changes=[call.args[0][1:] for call in run.call_args_list if '--bg' in call.args[0]]
        return url,changes

    def test_private_route_targets_loopback_and_reuses_matching_proxy(self):
        self.assertEqual(self.probe({}),('http://reader.test.ts.net:8768',
                         [['serve','--bg','--http=8768','http://127.0.0.1:8767']]))
        route={'Web':{'reader.test.ts.net:8768':{'Handlers':{'/':{'Proxy':'http://127.0.0.1:8767'}}}},
               'TCP':{'8768':{'HTTP':True}}}
        self.assertEqual(self.probe(route),('http://reader.test.ts.net:8768',[]))

    def test_funnel_and_occupied_port_preserve_local_only_access(self):
        self.assertEqual(self.probe({'AllowFunnel':{'reader.test.ts.net:8768':True}}),(None,[]))
        self.assertEqual(self.probe({'TCP':{'8768':{'HTTP':True}}}),(None,[]))
