import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from datetime import date
from core.datos import iso
from sports.nba.mercado import calendar,draft,parse_core,references,ARCHIVO

D=date(2026,12,22)
T="2026-12-22T20:00:00Z"
START="2026-12-23T01:00:00Z"
DK={"provider":{"name":"DraftKings"},"details":"BOS -2.5","overUnder":"221.5"}

class ESPN(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"fixture"
        self.f=SimpleNamespace(estado={"ESPN":"Error · HTTP 403"},last={})
        self.games=[dict(partido="NYK@BOS",utc=START,estado=1)]
        self.log=[]
        self.archive={}
        self.response={"items":[DK]}

    def read(self,label,url,parser,*args):
        self.log.append(url)
        if label==ARCHIVO:
            self.path.write_text("game_id,game_date,away_abbreviation,home_abbreviation,game_date_time\n123,2026-12-22,NY,BOS,2026-12-23T01:00:00Z\n")
        elif self.response is None:
            self.f.estado[label]="Error · HTTP 403"
            return None
        else:
            self.path.write_text(json.dumps(self.response))
        self.f.last[label]=T
        return parser(self.path)

    def check(self,events=None,stamp=T):
        def store(key,value,ts):
            self.archive[key]=value
        references(self.f,D,self.games,events or {},self.read,store,self.archive.get,lambda:iso(stamp),False)
        return self.games[0]

    def test_scoreboard_denegado(self):
        game=self.check()
        self.assertEqual(game["linea"]["overUnder"],221.5)
        self.assertIn("nba_schedule_2027.csv",self.log[0])
        self.assertTrue(self.log[1].endswith("/events/123/competitions/123/odds"))

    def test_archivo_tras_rechazo(self):
        self.check()
        self.response=None
        game=self.check()
        self.assertTrue(game["linea_vencida"])
        self.assertIn("403",game["estado_linea"])
        self.assertEqual(game["linea_utc"],T)
        self.assertIn("1 sin confirmar",self.f.estado["Líneas ESPN"])

    def test_rechazo_detiene_consultas(self):
        self.response=None
        self.f.last["ESPN"]=T
        self.f.estado["ESPN"]="Actualizada"
        self.games.append(dict(partido="DET@OKC",utc=START,estado=1))
        self.check({("NYK","BOS"):{"id":"1"},("DET","OKC"):{"id":"2"}})
        self.assertEqual(len(self.log),1)
        self.assertIn("pausada",self.games[1]["estado_linea"])

    def test_prepartido_cerrado(self):
        self.assertIn("cerrado",self.check(stamp=START)["estado_linea"])
        self.assertFalse(self.log)

    def test_otra_casa(self):
        self.response={"items":[dict(DK,provider={"name":"Otra"})]}
        self.assertFalse(self.check()["linea"])
        self.assertIn("1 sin línea verificable",self.f.estado["Líneas ESPN"])

    def test_referencia_incompleta(self):
        self.path.write_text(json.dumps({"items":[{"$ref":"https://example.org"}]}))
        self.assertRaises(ValueError,parse_core,self.path)

    def test_datos_invalidos(self):
        self.assertEqual(draft([dict(DK,details="texto",spread=True,overUnder="NaN")]),{})
        self.assertEqual(draft([dict(DK,provider={"name":"NO DraftKings"})]),{})

    def test_sin_consulta_duplicada(self):
        self.f.estado["ESPN"]="Actualizada"
        self.f.last["ESPN"]=T
        self.check({("NYK","BOS"):{"id":"123","linea":draft([DK])}})
        self.assertFalse(self.log)

    def test_sin_id_univoco(self):
        self.path.write_text("game_id,game_date,away_abbreviation,home_abbreviation\n1,2026-12-22,NY,BOS\n2,2026-12-22,NY,BOS\n3,2026-12-23,DET,OKC\n")
        self.assertEqual(calendar(self.path,D),{})

    def test_detalle_del_mismo_evento(self):
        from sports.nba.mercado import CORE,core_line
        url=CORE+"123/competitions/123/odds"
        def read(name,target,parse):
            self.assertIn(target,[url,url+"/41"])
            self.path.write_text(json.dumps({"items":[{"$ref":url+"/41?lang=en"}]} if target==url else DK))
            return parse(self.path)
        self.assertEqual(core_line(self.f,read,"123","NYK@BOS")[1],draft([DK]))
        self.path.write_text(json.dumps({"items":[{"$ref":url+"/41"}]}))
        self.assertRaises(ValueError,parse_core,self.path,url.replace("123","124"))
