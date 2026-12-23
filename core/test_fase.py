import unittest, tempfile, json, os
from unittest.mock import patch
from pathlib import Path
from core import publicar as p

class Prueba(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir,os.getcwd())
        os.chdir(tmp.name)
        Path("docs").mkdir()
        Path("datos").mkdir()
        Path("docs/index.html").write_text("prueba")
        self.a={"id":"A","utc":"2026-01-01T01:00:00+00:00"}
        self.b={"id":"B","utc":"2026-01-01T01:15:00+00:00"}
        p.write(p.GOOD,self.a)
        p.write(p.DATA,self.a)

    def test_serie(self):
        with patch.object(p,"fetch",side_effect=["prueba",json.dumps(self.b)]):
            p.verify(self.b,False)
        self.assertEqual(p.read(p.GOOD),self.b)

    def test_cache(self):
        with patch.object(p,"fetch",side_effect=["prueba",json.dumps(self.a)]):
            self.assertRaises(ValueError,p.verify,self.b,False)
        self.assertEqual(p.read(p.GOOD),self.a)

    def test_interrupcion(self):
        with patch.object(p,"fetch",side_effect=OSError):
            self.assertRaises(OSError,p.verify,self.b,False)
        self.assertEqual(p.read(p.GOOD),self.a)

    def test_push(self):
        with patch.object(p,"git"), patch.object(p,"sync"), patch.object(p,"run"), patch.object(p,"sample",return_value=self.b), patch.object(p,"send",side_effect=RuntimeError):
            self.assertRaises(RuntimeError,p.update)
        self.assertEqual(p.read(p.GOOD),self.a)

    def test_intervalos(self):
        c=p.C
        self.assertEqual(c["minutos"]*4,60)
        self.assertEqual(c["confirmaciones"],3)
        self.assertTrue(0<c["consulta_s"]<=c["refresco_s"]<c["espera_pages_s"])
        self.assertLess(c["espera_pages_s"]+2*c["timeout_s"],c["minutos"]*60)

    def test_privacidad(self):
        self.assertFalse(set(p.read(p.GOOD)) - {"utc","id","minutos","refresco"})

    def test_sdv_json(self):
        import sqlite3
        from datetime import date
        from sports.nba.sdv import setup,report
        c=sqlite3.connect(":memory:")
        self.addCleanup(c.close)
        setup(c)
        c.execute("insert into sdv_fuentes values(2027,'plantillas',null,'test','HTTP 403',0)")
        d=dict(self.b,partidos=[])
        report(c,date(2026,12,22),d)
        self.assertEqual(d,json.loads(json.dumps(d)))
        d["prueba"]=(1,None,"ok")
        with patch.object(p,"fetch",side_effect=["prueba",json.dumps(d)]):
            p.verify(d,False)
        self.assertEqual(p.read(p.GOOD),json.loads(json.dumps(d)))

    def test_dato_alterado(self):
        with patch.object(p,"fetch",side_effect=["prueba",json.dumps(dict(self.b,extra=2))]):
            self.assertRaisesRegex(ValueError,"contenido JSON",p.verify,self.b,False)
        self.assertEqual(p.read(p.GOOD),self.a)

    def test_html_anterior(self):
        with patch.object(p,"fetch",side_effect=["viejo",json.dumps(self.b)]):
            self.assertRaisesRegex(ValueError,"HTML",p.verify,self.b,False)
        self.assertEqual(p.read(p.GOOD),self.a)
