import unittest,json,tempfile,os
from unittest.mock import patch
from pathlib import Path
from urllib.error import HTTPError
from core.datos import db,Fuente,N,items,date,season
from sports.nba.archivo import box,plays,save_box,pending
from sports.nba.hoy import schedule,espn,manual,km,pdf
from sports.nba.pipeline import coverage,validate,build

G="0022500001"
D=date(2025,12,3)
T="2025-12-04T01:00:00Z"

class NBA(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir,os.getcwd())
        os.chdir(temp.name)
        self.c=db()
        self.addCleanup(self.c.close)
        self.f=Fuente(self.c)
        self.path=Path("example")
        self.game={"gameId":G,"gameStatus":3,"gameTimeUTC":T}
        for tid,name,pts,code in [(1,"homeTeam",100,"BOS"),(2,"awayTeam",80,"NYK")]:
            self.game[name]=dict(teamTricode=code,score=pts,periods=[dict(period=q,score=pts//4) for q in range(1,5)],
                players=[dict(personId=tid*10+i,name="Prueba",starter="1",statistics=dict(minutes="PT48M00.00S",points=pts//5)) for i in range(5)])

    def acta(self):
        self.path.write_text(json.dumps(dict(game=self.game)))
        return box(self.path,G,str(D))

    def test_acta(self):
        save_box(self.c,self.acta())
        self.assertRaises(Exception,save_box,self.c,self.acta())
        self.assertEqual(self.c.execute("select count(*) from cajas").fetchone()[0],10)

    def test_rechazos(self):
        self.game["homeTeam"]["score"]=99
        self.assertRaises(ValueError,self.acta)
        self.game["homeTeam"]["score"]=100
        self.game["homeTeam"]["players"][0]["statistics"]["points"]=0
        self.assertRaises(ValueError,self.acta)
        self.game["homeTeam"]["players"][0]["statistics"]["points"]=20
        self.game["gameTimeUTC"]="2025-12-10T01:00:00Z"
        self.assertRaises(ValueError,self.acta)

    def test_jugadas(self):
        save_box(self.c,self.acta())
        rows=[dict(period=q,clock="PT10M10S",actionType="2pt",possession=t,personId=t*10+i,teamId=t,teamTricode=code,
                   scoreAway="80",scoreHome="100") for q in range(1,5) for i in range(5) for t,code in [(1,"BOS"),(2,"NYK")]]
        self.path.write_text(json.dumps(dict(game=dict(gameId=G,actions=rows))))
        plays(self.c,self.path,G)
        self.assertEqual(self.c.execute("select sum(seg) from minutos").fetchone()[0],480*60)
        self.assertEqual(self.c.execute("select count(*) from periodos where posesiones_est>0").fetchone()[0],8)

    def test_bloques(self):
        self.path.write_text(json.dumps({"actions":[{"d":"x"*(N["lectura_bytes"]+1)},{"id":2}]}))
        self.assertEqual(len(list(items(self.path,"actions"))),2)

    def test_errores_http(self):
        for code,expected in [(403,1),(404,1),(429,1),(503,2)]:
            with patch("core.datos.time.sleep"),patch("core.datos.urlopen",side_effect=HTTPError("a",code,"",None,None)) as req:
                self.assertRaises(ValueError,self.f.get,"NBA","https://test",lambda x:1)
                self.assertEqual(req.call_count,expected)

    def test_cache(self):
        from io import BytesIO
        with patch("core.datos.time.sleep"),patch("core.datos.urlopen",return_value=BytesIO(b"ok")) as req:
            for _ in range(2):
                self.assertEqual(self.f.get("A","https://test",Path.read_bytes),b"ok")
            self.assertEqual(req.call_count,1)
        with patch("core.datos.time.sleep"),patch("core.datos.urlopen",side_effect=TimeoutError("timeout")):
            self.assertEqual(self.f.get("A","https://test",Path.read_bytes,0),b"ok")
            self.assertIn("Vencida",self.f.estado["A"])

    def test_fechas(self):
        self.game["gameDateTimeUTC"]=T
        self.path.write_text(json.dumps({"gameDates":[{"games":[self.game]}]}))
        self.assertEqual(schedule(self.path,D)[0][1],str(D))
        self.path.write_text(json.dumps({"gameDates":[{"games":[self.game,self.game]}]}))
        self.assertRaises(ValueError,schedule,self.path,D)
        self.assertEqual(season(date(2026,1,1)),2025)

    def test_espn(self):
        comp=dict(competitors=[dict(homeAway=side,team=dict(id=str(i),abbreviation=t)) for i,(side,t) in enumerate([("away","NY"),("home","BOS")])],odds=[dict(provider=dict(name="Otra"),spread=10)])
        self.path.write_text(json.dumps(dict(events=[dict(date=T,id="1",competitions=[comp],status=dict(type=dict(state="pre")))])))
        self.assertEqual(espn(self.path,D)["NYK","BOS"]["linea"],{})

    def test_historico(self):
        ids=list(pending(self.c,2024))
        self.assertEqual(len(set(k for k,_ in ids)),1230+7+15*7)
        self.assertTrue(all(len(k)==10 for k,_ in ids))
        self.assertEqual([x["anio"] for x in coverage(self.c,date(2026,12,22))["temporadas"]],[2025,2024,2023])
        self.assertEqual(N["regular"]*2,N["equipos"]*N["partidos_equipo"])
        self.assertTrue(0<N["tolerancia_s"]<60)
        self.assertTrue(0<N["lote"]*2*N["pausa_s"]<N["presupuesto_s"]<15*60)
        self.assertEqual(N["intentos_pdf"]*N["vigencia_min"],60)
        self.assertTrue(N["archivo_dias"]*1440>N["plantilla_min"]>N["vigencia_min"])
        self.assertEqual((N["timeout_s"],N["pausa_s"],N["fallos_seguidos"]),(12,2,3))
        self.assertTrue(290<km("BOS","NYK")<330)

    def test_privado_sin_red(self):
        manual(D)
        with open("privado/correcciones.csv","a") as f:
            f.write(str(D)+",NYK@BOS,linea,SECRETO,2.5,1.88\n")
        self.assertEqual(manual(D)["NYK@BOS"][0]["momio"],"1.88")
        with patch.object(Fuente,"get",side_effect=ValueError),patch("sports.nba.pipeline.history"):
            data=build()
            self.assertTrue(data["vencido"])
            self.assertNotIn("SECRETO",json.dumps(data))
        data["extra"]="x"*N["max_pagina_bytes"]
        self.assertRaises(ValueError,validate,data)

    def test_pdf(self):
        import types
        rows=[[(10,"Game"),(100,"Matchup"),(180,"Team"),(330,"Player"),(500,"Current"),(650,"Reason")],
              [(10,"12/03/2025"),(100,"NYK@BOS"),(180,"Boston Celtics"),(330,"Nombre"),(500,"Out")],
              [(180,"New York Knicks"),(330,"NOT YET SUBMITTED")]]
        words=[dict(top=i*20,x0=x,text=t) for i,row in enumerate(rows) for x,t in row]
        with patch("pdfplumber.open") as op:
            op.return_value.__enter__.return_value.pages=[types.SimpleNamespace(width=800,extract_words=lambda **kw:words)]
            result=pdf(None,D)
            self.assertEqual([i[2] for i in result["NYK@BOS"]],["Out","Pendiente"])

    def test_fallback_total(self):
        from sports.nba.hoy import snapshot
        from core.datos import now
        old=[dict(partido="NYK@BOS",linea={"details":"Ejemplo"})]
        with self.c:
            self.c.execute("insert into cortes values(?,?,?,?)",(str(D),"Jornada",now().isoformat(),json.dumps(old)))
        with patch.object(Fuente,"get",side_effect=ValueError):
            d=snapshot(self.f,D)
        self.assertTrue(d["vencido"])
        self.assertTrue(d["partidos"][0]["linea_vencida"])
        self.assertEqual(d["partidos"][0]["partido"],"NYK@BOS")

    def test_solo_espn(self):
        from sports.nba.hoy import snapshot
        from core.datos import now
        manual(D)
        with open("privado/correcciones.csv","a") as f:
            f.write(str(D)+",NYK@BOS,linea,SECRETO,2.5,1.88\n")
        def fake(label,*args):
            if label=="ESPN":
                self.f.last[label]=now().isoformat()
                return {("NYK","BOS"):{"equipos":{},"estado":1,"utc":T,"linea":{}}}
            raise ValueError(label)
        with patch.object(self.f,"get",side_effect=fake):
            data=snapshot(self.f,D)
        self.assertEqual(data["partidos"][0]["fuente"],"ESPN")
        self.assertNotIn("SECRETO",json.dumps(data))
        local=self.c.execute("select contenido from cortes where fuente='Consolidado privado'").fetchone()[0]
        self.assertIn("SECRETO",local)

    def test_respaldo(self):
        from sports.nba.hoy import snapshot
        from sports.nba.respaldo import fixtures
        row=dict(AwayTeam="New York Knicks",HomeTeam="Boston Celtics",DateUtc="2025-12-04 01:00:00Z",HomeTeamScore=90,AwayTeamScore=89)
        self.path.write_text(json.dumps([row]))
        def fake(name,url,parse,*args):
            if name.startswith("Fixture"):
                return parse(self.path)
            raise ValueError("HTTP 403")
        with patch.object(self.f,"get",side_effect=fake):
            out=snapshot(self.f,D)
        self.assertFalse(out["vencido"])
        game=out["partidos"][0]
        self.assertEqual(game["partido"],"NYK@BOS")
        self.assertFalse(game["acta"])
        self.assertEqual(game["linea"],{})
        self.assertEqual(self.c.execute("select count(*) from partidos").fetchone()[0],0)
        self.path.write_text(json.dumps([row,row]))
        self.assertRaises(ValueError,fixtures,self.path,2025)
        self.assertRaises(ValueError,fixtures,self.path,2024)

    def test_archivo_usuario(self):
        from sports.nba.hoy import snapshot
        manual(D)
        Path("privado/nba-2025.json").write_text(json.dumps([dict(AwayTeam="Boston Celtics", HomeTeam="Brooklyn Nets",DateUtc=T)]))
        with patch.object(self.f,"get",side_effect=ValueError):
            out=snapshot(self.f,D)
        self.assertTrue(out["vencido"])
        self.assertEqual(out["partidos"][0]["partido"],"BOS@BKN")

    def test_dos_fechas(self):
        from types import SimpleNamespace
        from sports.nba.hoy import availability
        def page(rows):
            words=[dict(top=i*20,x0=x,text=t) for i,row in enumerate(rows) for x,t in row]
            return SimpleNamespace(width=820,extract_words=lambda **kw:words)
        pages=[page([[(200,"Matchup"),(264,"Team"),(425,"PlayerName"),(586,"CurrentStatus"),(666,"Reason")],
                     [(24,"12/03/2025"),(201,"BOS@NYK"),(265,"Boston Celtics"),(426,"Ejemplo"),(587,"Out"),(667,"Parte")]]),
               page([[(667,"segunda")],[(265,"New York Knicks"),(426,"NOTYETSUBMITTED")],
                     [(24,"12/04/2025"),(201,"DET@ATL"),(265,"Detroit Pistons"),(426,"Otro"),(587,"Available")]])]
        with patch("pdfplumber.open") as op:
            op.return_value.__enter__.return_value.pages=pages
            a=pdf(None,D)
            self.assertEqual(list(a),["BOS@NYK"])
            self.assertEqual(a["BOS@NYK"][0][3],"Parte segunda")
            self.assertEqual(availability(a["BOS@NYK"])["New York Knicks"],{"reporte pendiente":1})
            self.assertEqual(list(pdf(None,date(2025,12,4))),["DET@ATL"])
            self.assertRaises(ValueError,pdf,None,date(2025,12,5))

    def test_limites_de_filas(self):
        from types import SimpleNamespace
        words=[dict(top=y,x0=x,text=t) for y,x,t in [
            (10,200,"Matchup"),(10,264,"Team"),(10,425,"PlayerName"),(10,586,"CurrentStatus"),(10,666,"Reason"),
            (40,24,"12/03/2025"),(40,201,"BOS@NYK"),(40,265,"Boston Celtics"),(40,426,"Ejemplo"),(40,587,"Out"),
            (33,667,"A"),(47,667,"B")]]
        page=SimpleNamespace(width=820,extract_words=lambda **kw:words,horizontal_edges=[dict(top=60,x0=421,x1=582)])
        with patch("pdfplumber.open") as op:
            op.return_value.__enter__.return_value.pages=[page]
            self.assertEqual(pdf(None,D)["BOS@NYK"][0][3],"A B")
        self.assertTrue(0<N["pdf_espacio_pt"]<1<N["pdf_margen_pt"]<10)
