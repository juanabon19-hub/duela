import json, time, sqlite3, os, shutil, hashlib, re
from datetime import datetime, timezone, date, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

CFG=json.loads((Path(__file__).resolve().parents[1]/"config.json").read_text())
N=CFG["nba"]
MX=ZoneInfo("America/Mexico_City")
ET=ZoneInfo("America/New_York")
def now():
    return datetime.now(timezone.utc)
def iso(s):
    return datetime.fromisoformat(s.replace("Z","+00:00"))
def season(d):
    return d.year-int(d.month<N["primer_mes"])
def require(ok,why):
    if not ok:
        raise ValueError(why)
def db():
    Path("datos").mkdir(exist_ok=True)
    con=sqlite3.connect("datos/nba.sqlite",timeout=N["timeout_s"])
    con.execute("pragma journal_mode=WAL")
    con.executescript("""
    create table if not exists partidos(id text primary key, temporada int, fecha text, utc text, visita text, local text, pv int, pl int, sede text, verificado text, unique(fecha,visita,local));
    create index if not exists temporada on partidos(temporada);
    create table if not exists cajas(id text,equipo text,jugador int,nombre text,seg real,pts int,reb int,ast int,t3 int,titular int,primary key(id,jugador));
    create table if not exists periodos(id text,equipo text,q int,pts int,posesiones_est int,primary key(id,equipo,q));
    create table if not exists jugadas(id text,n int,q int,reloj text,equipo int,jugador int,tipo text,subtipo text,posesion int,descripcion text,pv int,pl int,primary key(id,n));
    create table if not exists minutos(id text,jugador int,q int,seg real,primary key(id,jugador,q));
    create table if not exists detalle(id text primary key,acciones int,rotacion text);
    create table if not exists cortes(fecha text,fuente text,utc text,contenido text,primary key(fecha,fuente,utc));
    create table if not exists errores(id text primary key,motivo text,utc text);
    create table if not exists cache(clave text primary key,utc text,ruta text);
    create table if not exists agenda(id text primary key,fecha text,estado int,utc text,visita text,local text,sede text);
    create table if not exists indices(anio int,tipo text,id text primary key,fecha text);
    """)
    return con

# Procesa los elementos de una lista JSON uno por uno, incluso si cruza bloques.
def items(path,key):
    decoder=json.JSONDecoder()
    with path.open(encoding="utf-8-sig") as f:
        buf=""
        while True:
            chunk=f.read(N["lectura_bytes"])
            require(chunk,"Lista ausente: "+str(key))
            buf=buf[-128:]+chunk
            m=re.match(r"\s*\[",buf) if key is None else re.search('"'+key+r'"\s*:\s*\[',buf)
            require(key is not None or m,"Lista JSON ausente")
            if m:
                buf=buf[m.end():]
                break
        while True:
            buf=buf.lstrip(" \r\n\t,")
            if buf.startswith("]"):
                return
            try:
                row,end=decoder.raw_decode(buf)
            except ValueError:
                block=f.read(N["lectura_bytes"])
                require(block,"JSON incompleto")
                buf+=block
                continue
            yield row
            buf=buf[end:]

class Fuente:
    def __init__(self,con):
        self.con=con
        self.estado={}
        self.last={}
        self.limite=None
        Path("datos/cache").mkdir(exist_ok=True)

    def get(self,label,url,parse,ttl=None,stale=True):
        k=hashlib.sha256(url.encode()).hexdigest()
        old=self.con.execute("select utc,ruta from cache where clave=?",(k,)).fetchone()
        ttl=N["vigencia_min"] if ttl is None else ttl
        if old and Path(old[1]).exists() and 0<=(now()-iso(old[0])).total_seconds()<ttl*60:
            try:
                val=parse(Path(old[1]))
                self.last[label]=old[0]
                self.estado[label]="Caché vigente"
                return val
            except Exception:
                pass
        stamp=now().isoformat()
        path=Path("datos/cache")/(k+"."+str(os.getpid())+".tmp")
        for i in range(1+N["reintentos"]):
            try:
                if self.limite and time.monotonic()>self.limite:
                    raise TimeoutError("Continúa en el próximo ciclo")
                time.sleep(N["pausa_s"])
                req=Request(url,headers={"User-Agent":"Duela/1.0 (estadisticas NBA)","Accept":"*/*"})
                with urlopen(req,timeout=N["timeout_s"]) as r,path.open("wb") as out:
                    shutil.copyfileobj(r,out)
                    expected=getattr(r,"headers",{}).get("Content-Length")
                    if expected and out.tell()!=int(expected):
                        raise ValueError("Descarga truncada")
                val=parse(path)
                dest=path.with_name(k+".dat")
                path.replace(dest)
                with self.con:
                    self.con.execute("replace into cache values(?,?,?)",(k,stamp,str(dest)))
                self.estado[label]="Actualizada"
                self.last[label]=stamp
                return val
            except Exception as e:
                path.unlink(missing_ok=True)
                msg="HTTP "+str(e.code) if isinstance(e,HTTPError) else (type(e).__name__ if isinstance(e,OSError) else str(e)[:150])
                if isinstance(e,HTTPError):
                    e.close()
                if isinstance(e,HTTPError) and e.code in N["sin_reintento"]:
                    break
                if not isinstance(e,OSError):
                    break
        self.estado[label]="Error · "+msg
        if stale and old and Path(old[1]).exists():
            val=parse(Path(old[1]))
            self.estado[label]="Vencida · "+msg
            self.last[label]=old[0]
            return val
        raise ValueError(label+" · "+msg)
