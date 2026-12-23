import json, os, subprocess, sys, time, uuid
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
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
    result = json.loads(fetch("https://api.github.com/repos/"+REPO+"?v="+uuid.uuid4().hex))
    if result["full_name"] != REPO or result["private"]:
        raise ValueError("Repositorio incorrecto o privado")
    return dict(utc=now().isoformat(), id=uuid.uuid4().hex, minutos=C["minutos"], refresco=C["refresco_s"])

def verify(expected, wait=True):
    if not expected.get("id"):
        raise ValueError("Aún no hay corte para verificar")
    until = time.monotonic() + (C["espera_pages_s"] if wait else 0)
    while True:
        try:
            suffix = "?v="+uuid.uuid4().hex
            page = fetch(SITE+suffix)
            data = json.loads(fetch(SITE+"datos.json"+suffix))
            if page.replace("\r\n","\n") != Path("docs/index.html").read_text(encoding="utf8") or data != expected:
                raise ValueError("Pages aún no muestra la versión enviada")
            if GOOD.exists() and read(GOOD)["utc"] > data["utc"]:
                raise ValueError("Hora anterior al último corte confirmado")
            write(GOOD, data)
            print("Confirmado", SITE, data["utc"], flush=True)
            return
        except (OSError, ValueError) as exc:
            if time.monotonic() >= until:
                raise
            print("Verificando...", exc, flush=True)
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
        git("commit","-m","Corte de prueba "+data["utc"],"--","docs/datos.json")
    except Exception:
        git("restore","--staged","--worktree","--","docs/datos.json")
        raise
    send()
    verify(data)
    return data

def backup():
    import zipfile
    path=LOCAL/"Duela_viejo.zip"
    if not path.exists():
        tmp=path.with_suffix(".tmp")
        with urlopen("https://codeload.github.com/dnklrghst/duela-nba/zip/refs/heads/main",timeout=90) as src, tmp.open("wb") as out:
            import shutil
            shutil.copyfileobj(src,out)
        with zipfile.ZipFile(tmp) as z:
            if not z.namelist() or z.testzip():
                raise ValueError("Respaldo incompleto")
        tmp.replace(path)
    print("Respaldo",path,flush=True)

def install():
    run(sys.executable,"-m","unittest","discover","-s","core")
    backup()
    if run("gh","api","user","--jq",".login")!=USER:
        raise ValueError("Cuenta incorrecta")
    git("config","user.name","Duela")
    git("config","user.email","370585683+"+USER+"@users.noreply.github.com")
    git("config","--replace-all","credential.https://github.com.helper","")
    git("config","--add","credential.https://github.com.helper","!gh auth git-credential")
    if "origin" not in git("remote").splitlines():
        git("remote","add","origin",REMOTE)
    check()
    if not (LOCAL/"repo.json").exists():
        created=json.loads(run("gh","api","user/repos","--input","-",body=json.dumps({"name":"duela","private":False})))
        write(LOCAL/"repo.json",created["id"])
    if json.loads(run("gh","api","repos/"+REPO))["id"]!=read(LOCAL/"repo.json"):
        raise ValueError("Cambió el repositorio de destino")
    if not git("ls-remote","--heads","origin","main"):
        send()  # rama inicialmente vacía
    else:
        sync()
    pages="repos/"+REPO+"/pages"
    try:
        cfg=json.loads(run("gh","api",pages))
    except RuntimeError as e:
        if "404" not in str(e):
            raise
        cfg=json.loads(run("gh","api",pages,"--input","-",body=json.dumps({"build_type":"legacy","source":{"branch":"main","path":"/docs"}})))
    if cfg["source"]["path"]!="/docs" or cfg["source"]["branch"]!="main":
        raise ValueError("Revisar origen de Pages")
    cuts=[]
    for i in range(C["confirmaciones"]):
        print("Prueba",i+1,"de",C["confirmaciones"],flush=True)
        cuts.append(update()["utc"])
    print(tasks("crear"))
    sync()
    Path("PROGRESO.md").write_text("# Fase 0\nRespaldo y tarea configurados. Cortes confirmados en UTC\n\n"+"\n".join("- "+t for t in cuts)+"\n\nPendiente — confirmar fase 1. Sin errores en esta serie.\n",encoding="utf8")
    git("commit","-m","Registrar comprobaciones","--","PROGRESO.md")
    send()
    print("FASE 0 COMPLETA",SITE)

def tasks(mode):
    return run("powershell.exe","-NoProfile","-NonInteractive","-Command",
               Path("core/tarea.ps1").read_text(encoding="utf8").replace("MODO_DUELA",mode))

def main(mode):
    if mode=="instalar":
        print(tasks("revisar"))
        install()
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
