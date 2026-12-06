"""Tests du module PL (allocation.solve_pl) sur le jeu de référence commun."""
import copy, json, unittest
from allocation import TOL, solve_pl

def exemple_data():
    return {
      "period_duration_hours": 1,
      "servers": [
        {
          "server_id": "S1",
          "cpu_capacity": 8,
          "idle_power_w": 40,
          "max_power_w": 80,
          "maintenance_periods": 2
        },
        {
          "server_id": "S2",
          "cpu_capacity": 8,
          "idle_power_w": 60,
          "max_power_w": 124,
          "maintenance_periods": 0
        },
        {
          "server_id": "S3",
          "cpu_capacity": 8,
          "idle_power_w": 90,
          "max_power_w": 186,
          "maintenance_periods": 0
        }
      ],
      "periods": [
        {
          "period_id": "T1",
          "electricity_price_dt_kwh": 0.3,
          "max_parallel_maintenance": 1
        },
        {
          "period_id": "T2",
          "electricity_price_dt_kwh": 0.3,
          "max_parallel_maintenance": 1
        },
        {
          "period_id": "T3",
          "electricity_price_dt_kwh": 0.3,
          "max_parallel_maintenance": 1
        },
        {
          "period_id": "T4",
          "electricity_price_dt_kwh": 0.3,
          "max_parallel_maintenance": 1
        }
      ],
      "workloads": [
        {
          "workload_id": "W1",
          "period_id": "T1",
          "cpu_demand": 12
        },
        {
          "workload_id": "W2",
          "period_id": "T1",
          "cpu_demand": 8
        },
        {
          "workload_id": "W1",
          "period_id": "T2",
          "cpu_demand": 7
        },
        {
          "workload_id": "W2",
          "period_id": "T2",
          "cpu_demand": 5
        },
        {
          "workload_id": "W1",
          "period_id": "T3",
          "cpu_demand": 5
        },
        {
          "workload_id": "W2",
          "period_id": "T3",
          "cpu_demand": 3
        },
        {
          "workload_id": "W1",
          "period_id": "T4",
          "cpu_demand": 4
        },
        {
          "workload_id": "W2",
          "period_id": "T4",
          "cpu_demand": 2
        }
      ],
      "allocation_preferences": [
        {
          "server_id": "S1",
          "workload_id": "W1",
          "penalty": 0
        },
        {
          "server_id": "S1",
          "workload_id": "W2",
          "penalty": 2
        },
        {
          "server_id": "S2",
          "workload_id": "W1",
          "penalty": 1
        },
        {
          "server_id": "S2",
          "workload_id": "W2",
          "penalty": 0
        },
        {
          "server_id": "S3",
          "workload_id": "W1",
          "penalty": 2
        },
        {
          "server_id": "S3",
          "workload_id": "W2",
          "penalty": 1
        }
      ]
    }

PROVISIONED={(f'S{i}',f'T{t}'):v for t,row in enumerate([(8,8,4),(8,4,0),(0,8,0),(0,6,0)],1) for i,v in enumerate(row,1)}
def exemple_scheduling(provisioned=None):
    p=dict(PROVISIONED if provisioned is None else provisioned)
    return dict(status='optimal',message='',schedule=[dict(server_id=s,period_id=t,active=int(c>0),provisioned_cpu=c) for (s,t),c in p.items()])

def by_key(result):
    return {(r['server_id'],r['workload_id'],r['period_id']):r['allocated_cpu'] for r in result['allocations']}

class TestNominal(unittest.TestCase):
    def setUp(self):
        self.data=exemple_data()
        self.sched=exemple_scheduling()
        self.res=solve_pl(self.data,self.sched)

    def test_score_et_statut(self):
        self.assertEqual(self.res['status'],'optimal')
        self.assertAlmostEqual(self.res['objective_value'],19,delta=TOL)

    def test_tous_les_triplets_presents(self):
        self.assertEqual(len(self.res['allocations']),24)
        self.assertEqual(len(by_key(self.res)),24)

    def test_demandes_satisfaites_exactement(self):
        a=by_key(self.res)
        for r in self.data['workloads']:
            self.assertAlmostEqual(sum(a[s,r['workload_id'],r['period_id']] for s in ('S1','S2','S3')),r['cpu_demand'],delta=TOL)

    def test_capacites_provisionnees_respectees(self):
        a=by_key(self.res)
        for (s,t),v in PROVISIONED.items():
            self.assertLessEqual(sum(a[s,w,t] for w in ('W1','W2')),v+TOL)

    def test_quantites_non_negatives(self):
        for r in self.res['allocations']:
            self.assertGreaterEqual(r['allocated_cpu'],0)

    def test_periodes_forcees_T3_T4(self):
        a=by_key(self.res)
        for w,t,v in [('W1','T3',5),('W2','T3',3),('W1','T4',4),('W2','T4',2)]:
            self.assertAlmostEqual(a['S2',w,t],v,delta=TOL)

    def test_serveur_off_ou_maintenance_zero(self):
        a=by_key(self.res)
        for (s,t),v in PROVISIONED.items():
            if v==0:
                for w in ('W1','W2'):
                    self.assertAlmostEqual(a[s,w,t],0,delta=TOL)

    def test_sortie_serialisable_json(self):
        json.dumps(self.res)

    def test_entrees_non_modifiees(self):
        d,h=exemple_data(),exemple_scheduling()
        x,y=copy.deepcopy(d),copy.deepcopy(h)
        solve_pl(d,h)
        self.assertEqual(d,x)
        self.assertEqual(h,y)

    def test_duree_multiplie_le_score(self):
        d=exemple_data()
        d['period_duration_hours']=2
        self.assertAlmostEqual(solve_pl(d,self.sched)['objective_value'],38,delta=TOL)


class TestDemandeNulle(unittest.TestCase):
    def test_workload_a_demande_nulle(self):
        d=exemple_data()
        for r in d['workloads']:
            if r['workload_id']=='W2':r['cpu_demand']=0
        res=solve_pl(d,exemple_scheduling())
        self.assertEqual(res['status'],'optimal')
        for key,value in by_key(res).items():
            if key[1]=='W2':self.assertAlmostEqual(value,0,delta=TOL)
        self.assertAlmostEqual(res['objective_value'],13,delta=TOL)

    def test_une_seule_periode_nulle(self):
        d=exemple_data()
        for r in d['workloads']:
            if r['period_id']=='T2':r['cpu_demand']=0
        res=solve_pl(d,exemple_scheduling())
        self.assertEqual(res['status'],'optimal')
        for key,value in by_key(res).items():
            if key[2]=='T2':self.assertAlmostEqual(value,0,delta=TOL)


class TestInfaisable(unittest.TestCase):
    def test_capacite_insuffisante(self):
        p=dict(PROVISIONED)
        p['S2','T3']=4
        r=solve_pl(exemple_data(),exemple_scheduling(p))
        self.assertEqual(r['status'],'infeasible')
        self.assertTrue(r['message'])
        self.assertNotIn('allocations',r)

    def test_tous_serveurs_off_avec_demande(self):
        p={k:(0 if k[1]=='T4' else v) for k,v in PROVISIONED.items()}
        self.assertEqual(solve_pl(exemple_data(),exemple_scheduling(p))['status'],'infeasible')


class TestCasLimites(unittest.TestCase):
    def test_valeurs_decimales(self):
        d=exemple_data()
        for row in d['workloads']:
            if (row['workload_id'],row['period_id'])==('W1','T3'):row['cpu_demand']=4.5
        p=dict(PROVISIONED)
        p['S2','T3']=7.5
        r=solve_pl(d,exemple_scheduling(p))
        self.assertEqual(r['status'],'optimal')
        self.assertAlmostEqual(by_key(r)['S2','W1','T3'],4.5,delta=TOL)

    def test_capacite_superieure_a_la_demande(self):
        p=dict(PROVISIONED)
        p['S3','T3']=8
        r=solve_pl(exemple_data(),exemple_scheduling(p))
        self.assertEqual(r['status'],'optimal')
        self.assertAlmostEqual(r['objective_value'],19,delta=TOL)


class TestValidationEntrees(unittest.TestCase):
    def test_planning_plm_non_optimal(self):
        d,h=exemple_data(),exemple_scheduling()
        h['status']='infeasible'
        self.assertEqual(solve_pl(d,h)['status'],'error')

    def test_serveur_off_avec_cpu_provisionne(self):
        d,h=exemple_data(),exemple_scheduling()
        for row in h['schedule']:
            if (row['server_id'],row['period_id'])==('S1','T3'):row.update(active=0,provisioned_cpu=4)
        self.assertEqual(solve_pl(d,h)['status'],'error')

    def test_penalite_manquante(self):
        d,h=exemple_data(),exemple_scheduling()
        d['allocation_preferences'].pop()
        self.assertEqual(solve_pl(d,h)['status'],'error')

    def test_demande_manquante(self):
        d,h=exemple_data(),exemple_scheduling()
        d['workloads'].pop()
        self.assertEqual(solve_pl(d,h)['status'],'error')

    def test_ligne_planning_manquante(self):
        d,h=exemple_data(),exemple_scheduling()
        h['schedule'].pop()
        self.assertEqual(solve_pl(d,h)['status'],'error')

    def test_cle_manquante(self):
        d,h=exemple_data(),exemple_scheduling()
        del d['periods']
        self.assertEqual(solve_pl(d,h)['status'],'error')

    def test_duree_invalide(self):
        d,h=exemple_data(),exemple_scheduling()
        d['period_duration_hours']=0
        self.assertEqual(solve_pl(d,h)['status'],'error')

if __name__=='__main__':
    unittest.main(verbosity=2)
