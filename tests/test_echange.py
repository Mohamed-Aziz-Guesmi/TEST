"""Essai réel PLM → PL. Nécessite gurobipy et une licence utilisable."""
import json
from pathlib import Path
import unittest
from scheduling import solve_plm
from allocation import solve_pl

def read(name, folder='data'):
    return json.loads((Path(__file__).resolve().parents[1] / folder / name).read_text(encoding='utf-8-sig'))

class Echange(unittest.TestCase):
    def test_plm_pl(self):
        data = read('exemple_commun.json', 'exemples')
        h = solve_plm(data, read('selection_reference.json'))
        self.assertEqual(h['status'],'optimal',h['message'])
        self.assertAlmostEqual(h['total_electricity_cost_dt'],.2238,delta=1e-6)
        a = solve_pl(data,h)
        self.assertEqual(a['status'],'optimal',a['message'])
        self.assertAlmostEqual(a['objective_value'],19,delta=1e-6)
        rows = a['allocations']
        self.assertEqual(len(rows),24)
        for table, field, amount in [(data['workloads'],'workload_id','cpu_demand'),(h['schedule'],'server_id','provisioned_cpu')]:
            for r in table:
                total = sum(x['allocated_cpu'] for x in rows if x[field]==r[field] and x['period_id']==r['period_id'])
                self.assertAlmostEqual(total,r[amount],delta=1e-6)
