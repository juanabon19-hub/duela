import json, os, subprocess, sys, time, uuid
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
if os.name=="nt":
    binaries=Path(os.environ.get("ProgramFiles",r"C:\Program Files"))
    os.environ["PATH"]=os.pathsep.join([str(binaries/"Git"/"cmd"),str(binaries/"GitHub CLI"),os.environ.get("PATH","")])
sys.path.insert(0,str(ROOT))
C = json.loads(Path("config.json").read_text())
LOCAL = Path("datos")
LOCAL.mkdir(exist_ok=True)
GOOD = LOCAL/"confirmado.json"
DATA = Path("docs/datos.json")
USER = "juanabon19-hub"
REPO = USER + "/duela"
REMOTE = "https://github.com/" + REPO + ".git"
SITE = "https://" + USER + ".github.io/duela/"
TASK = "Duela_Publicar"
os.environ.update(GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")

def run(*args, body=None, limit=180):
    p = subprocess.run(args, input=body, capture_output=True, encoding="utf-8",
                       errors="replace", timeout=limit)
    if p.returncode:
        raise RuntimeError(" ".join(args)+"\n"+p.stdout+p.stderr)
    return p.stdout.strip()

def git(*args):
    return run("git", *args)

def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2)+"\n", encoding="utf8")
    temp.replace(path)

def read(path):
    return json.loads(path.read_text(encoding="utf8"))

def now():
    return datetime.now(timezone.utc)

def age():
    if not GOOD.exists():
        return "Sin confirmaciones locales"
    seconds = (now()-datetime.fromisoformat(read(GOOD)["utc"])).total_seconds()
    return f"Última actualización correcta: hace {max(0,int(seconds//60))} min"

def fetch(url):
    with urlopen(Request(url, headers={"Cache-Control":"no-cache"}), timeout=C["timeout_s"]) as r:
        return r.read().decode("utf8")

def sample():
    from sports.nba.pipeline import build
    return dict(build(),utc=now().isoformat(), id=uuid.uuid4().hex, minutos=C["minutos"], refresco=C["refresco_s"])

def verify(expected, wait=True):
    if not expected.get("id"):
        raise ValueError("Aún no hay corte para verificar")
    # JSON representa tanto tuplas como listas con el mismo tipo de arreglo.
    expected = json.loads(json.dumps(expected, allow_nan=False))
    html = Path("docs/index.html").read_text(encoding="utf8")
    previous_error = None
    until = time.monotonic() + (C["espera_pages_s"] if wait else 0)
    while True:
        try:
            suffix = "?v="+uuid.uuid4().hex
            page = fetch(SITE+suffix)
            data = json.loads(fetch(SITE+"datos.json"+suffix))
            if page.replace("\r\n","\n") != html:
                raise ValueError("El HTML publicado aún difiere de la versión local")
            if not isinstance(data,dict) or data.get("id")!=expected["id"]:
                raise ValueError("El identificador del corte publicado es distinto")
            if data != expected:
                raise ValueError("Mismo identificador pero contenido JSON distinto")
            if GOOD.exists() and read(GOOD)["utc"] > data["utc"]:
                raise ValueError("Hora anterior al último corte confirmado")
            write(GOOD, data)
            print("Confirmado", SITE, data["utc"], flush=True)
            return
        except (OSError, ValueError) as exc:
            if time.monotonic() >= until:
                raise
            if str(exc) != previous_error:
                print("Verificando...", exc, "· se reintentará durante el plazo configurado", flush=True)
                previous_error = str(exc)
            time.sleep(C["consulta_s"])

def check():
    if git("branch","--show-current")!="main" or git("remote","get-url","--push","origin")!=REMOTE or git("remote","get-url","origin")!=REMOTE:
        raise ValueError("Revisar rama y origen")
    if git("status","--porcelain","--untracked-files=no"):
        raise ValueError("Hay cambios locales pendientes. No se sobrescriben.")
    if run("gh","api","user","--jq",".login")!=USER:
        raise ValueError("Revisa tu sesión de GitHub CLI")

def sync():
    check()
    git("pull","--rebase","origin","main")
    check()
    if git("ls-files","datos","privado",".venv"):
        raise ValueError("Se detectaron archivos privados en Git")

def send():
    git("push","origin","main")

def update():
    sync()
    data = sample()
    if read(DATA).get("utc","") >= data["utc"]:
        raise ValueError("Verifica el reloj de Windows")
    run(sys.executable,"-m","unittest","discover","-s","core")
    write(DATA,data)
    try:
        git("add","--","docs/datos.json")
        git("commit","-m","Jornada NBA "+data["utc"],"--","docs/datos.json")
    except Exception:
        git("restore","--staged","--worktree","--","docs/datos.json")
        raise
    send()
    verify(data)
    (LOCAL/"fase1_lista").touch()
    return data

def main(mode):
    if mode=="instalar":
        raise ValueError("La base ya está instalada. Usa Actualizar.cmd")
    elif mode=="verificar":
        verify(read(DATA),False)
    elif mode=="actualizar":
        update()
    else:
        raise ValueError(mode)

if __name__=="__main__":
    mode=sys.argv[1]
    if mode=="auto":
        sys.stdout=sys.stderr=open(LOCAL/"tarea.log","a",encoding="utf8",buffering=1)
        print(now())
        mode="actualizar"
    try:
        import msvcrt
        with (LOCAL/"control.lock").open("a+b") as lock:
            lock.seek(0)
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
            main(mode)
    except Exception as exc:
        print("ERROR",exc)
        for cmd in [("status",),("remote","-v")]:
            try:
                print(git(*cmd))
            except Exception as err:
                print(err)
        print(age())
        sys.exit(1)
