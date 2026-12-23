import csv,os,tempfile,unittest
from pathlib import Path
from datetime import date
from core.datos import db,Fuente,N
from sports.nba.sdv import setup,ingest,report,pull,plan
from unittest.mock import patch

class Archive(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir,os.getcwd())
        os.chdir(tmp.name)
        self.c=db()
        self.addCleanup(self.c.close)
        setup(self.c)
        self.today=date(2026,12,22)
        self.teams=[["game_id","season","game_date","team_abbreviation","team_home_away","team_score"],
                    [123,2027,"2026-12-01","NY","away",90],[123,2027,"2026-12-01","BOS","home",100]]
        self.box=[["game_id","season","game_date","team_id","athlete_id","athlete_display_name","minutes","points","total_rebounds","assists","three_point_field_goals_made"]]
        for team,p in [(18,18),(2,20)]:
            for i in range(5):
                self.box.append([123,2027,"2026-12-01",team,team*10+i,"Prueba",48,p,2,1,1])
        self.pbp=[["game_id","game_play_number","period_number","away_score","home_score","clock_display_value","type_text"]]
        for i,v in enumerate([20,40,60,90],1):
            self.pbp.append([123,i,i,v,i*25,"0:00","End of period"])

    def load(self,name,rows):
        path=Path("file.csv")
        with path.open("w",newline="") as fd:
            csv.writer(fd).writerows(rows)
        return ingest(self.c,path,name,2027)

    def result(self):
        data={"partidos":[]}
        report(self.c,self.today,data)
        return data["sdv"][0]

    def test_sdv(self):
        self.load("equipos",self.teams)
        self.assertEqual(self.result()["cajas"],0)
        self.load("jugadores",self.box)
        self.load("acciones",self.pbp)
        self.assertEqual(self.result()["cajas"],1)
        self.assertEqual(self.result()["periodos"],1)
        self.assertEqual(self.c.execute("select pv,pl from sdv_cuartos where q=4").fetchone(),(30,25))
        self.load("acciones",self.pbp)
        self.assertEqual(self.result()["acciones"],4)

    def test_bad_points(self):
        self.box[-1][7]=12
        self.load("equipos",self.teams)
        self.load("jugadores",self.box)
        self.assertEqual(self.result()["cajas"],0)

    def test_bad_periods(self):
        self.load("equipos",self.teams)
        self.load("jugadores",self.box)
        self.pbp[-1][3]=89
        self.load("acciones",self.pbp)
        self.assertEqual(self.result()["periodos"],0)

    def test_shorter(self):
        self.load("equipos",self.teams)
        with self.assertRaises(ValueError):
            self.load("equipos",self.teams[:-1])
        self.assertEqual(self.c.execute("select count(*) from sdv_equipos").fetchone()[0],2)
        with self.assertRaises(Exception):
            self.load("equipos",self.teams+self.teams[1:])
        self.assertEqual(self.c.execute("select count(*) from sdv_equipos").fetchone()[0],2)

    def test_roster(self):
        self.load("plantillas",[["athlete_id","full_name","team_id"],[123,"Privado",2]])
        d={"partidos":[{"contexto":[{"equipo":"BOS","plantilla":None}]}]}
        report(self.c,self.today,d)
        self.assertTrue(d["partidos"][0]["contexto"][0]["archivo"])
        self.assertNotIn("Privado",str(d))

    def test_schedule(self):
        groups=list(plan(self.c,self.today))
        self.assertEqual([g[0][0] for g in groups[:N["sdv_grupos"]]],["plantillas","equipos"])
        self.assertEqual([g[0][1] for g in groups if g[0][0]=="acciones"],[2027,2026,2025,2024])
        self.assertGreaterEqual(N["sdv_espera_min"],N["vigencia_min"])
        f=Fuente(self.c)
        def deny(name,*args,**kw):
            f.estado[name]="Error · HTTP 403"
            raise ValueError()
        with patch.object(f,"get",side_effect=deny) as m:
            pull(f,self.today)
            self.assertEqual(m.call_count,1)
        self.assertNotEqual(next(plan(self.c,self.today))[0][0],"plantillas")

    def test_rotation(self):
        self.assertEqual(N["sdv_redondeo_s"],60/2)
        for row in self.box[1:]:
            row[5]="Jugador "+str(row[4])
        self.load("equipos",self.teams)
        self.load("jugadores",self.box)
        rows=[self.pbp[0]+["athlete_id_1"]]
        for row in self.pbp[1:]:
            for j,player in enumerate(self.box[1:]):
                rows.append([123,len(rows),row[2],row[3],row[4],"0:00","Jump Shot",player[4]])
        self.load("acciones",rows)
        self.assertEqual(self.result()["rotaciones"],1)
        self.assertEqual(self.c.execute("select sum(seg) from sdv_minutos").fetchone()[0],480*60)
        self.box[1][6]=20
        self.load("jugadores",self.box)
        self.assertEqual(self.result()["rotaciones"],0)

    def test_guard(self):
        self.load("equipos",self.teams)
        self.load("jugadores",self.box)
        self.box[1][7]=1
        with self.assertRaises(ValueError):
            self.load("jugadores",self.box)
        self.assertEqual(self.result()["cajas"],1)
