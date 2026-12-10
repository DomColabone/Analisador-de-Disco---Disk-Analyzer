import ctypes
import json
import random
import struct
import time
import os
import shutil
import subprocess
import sys
import threading
import traceback
from tkinter import *
from tkinter import messagebox, filedialog, ttk

# ---------------------------------------------------------------------------
# PARTE 1 - Espaço em disco (código original)
# ---------------------------------------------------------------------------

def get_size(path):
    """Retorna o tamanho total dos arquivos e diretórios dentro do caminho especificado em MB."""
    total_size = 0
    for dirpath, dirnames, filenames in os.walk(path):
        for filename in filenames:
            filepath = os.path.join(dirpath, filename)
            try:
                total_size += os.path.getsize(filepath)
            except OSError:
                continue
    return total_size / (1024 * 1024)  # Converte para MB


def list_large_files(path, threshold_mb=100):
    """Lista arquivos maiores que o limite especificado (em MB)."""
    large_files = []
    for dirpath, dirnames, filenames in os.walk(path):
        for filename in filenames:
            filepath = os.path.join(dirpath, filename)
            try:
                file_size = os.path.getsize(filepath) / (1024 * 1024)  # Tamanho em MB
                if file_size > threshold_mb:
                    large_files.append((filepath, file_size))
            except OSError:
                continue
    return large_files


def check_disk_space(path):
    """Espaço total, usado e livre em GB.
    ATENÇÃO: isso mede só ESPAÇO LIVRE, não a saúde física do HD.
    A saúde real vem do SMART (veja a parte 2)."""
    try:
        total, used, free = shutil.disk_usage(path)
    except FileNotFoundError:
        path = os.path.abspath(os.sep)
        total, used, free = shutil.disk_usage(path)

    gb = 1024 ** 3
    free_percentage = (free / total) * 100

    if free_percentage > 20:
        space_status = "Espaço confortável"
    elif free_percentage > 10:
        space_status = "Espaço ficando curto"
    else:
        space_status = "Espaço quase cheio"

    return total / gb, used / gb, free / gb, space_status


def print_report(path, threshold_mb=100):
    """Gera um relatório de uso de espaço e arquivos grandes."""
    total_size = get_size(path)
    large_files = list_large_files(path, threshold_mb)

    result = f"Uso total de espaço em '{path}': {total_size:.2f} MB\n"

    if large_files:
        result += "\nArquivos maiores que o limite especificado:\n"
        large_files.sort(key=lambda x: x[1], reverse=True)  # maiores primeiro
        for file_path, file_size in large_files:
            result += f"  {file_size:>10.2f} MB   {file_path}\n"
    else:
        result += "\nNenhum arquivo grande encontrado."

    return result


# ---------------------------------------------------------------------------
# PARTE 2 - Saúde real do HD/SSD via SMART (usa o smartctl / smartmontools)
# ---------------------------------------------------------------------------

def find_smartctl():
    """Procura o smartctl no PATH e nos locais padrão de instalação do Windows."""
    exe = shutil.which("smartctl")
    if exe:
        return exe
    candidatos = [
        r"C:\Program Files\smartmontools\bin\smartctl.exe",
        r"C:\Program Files (x86)\smartmontools\bin\smartctl.exe",
    ]
    for caminho in candidatos:
        if os.path.exists(caminho):
            return caminho
    return None


def run_smartctl(args):
    """Roda o smartctl e devolve o JSON já convertido (ou None se falhar).
    Obs.: o smartctl devolve código de saída diferente de 0 em vários casos
    mesmo com dados válidos, por isso não checamos o returncode."""
    exe = find_smartctl()
    if not exe:
        return None
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        proc = subprocess.run([exe] + args, capture_output=True, text=True,
                              timeout=90, creationflags=flags)
        return json.loads(proc.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
        return None


def list_drives():
    """Lista os discos físicos encontrados pelo smartctl."""
    data = run_smartctl(["--scan", "--json"])
    if not data:
        return []
    return data.get("devices", [])


def list_drive_labels():
    """Devolve [(texto para o menu, dispositivo)] dos discos físicos detectados."""
    itens = []
    for dev in list_drives():
        nome, tipo = dev.get("name"), dev.get("type")
        args = ["-i", "--json"] + (["-d", tipo] if tipo else []) + [nome]
        d = run_smartctl(args) or {}
        modelo = d.get("model_name") or "Disco"
        cap = (d.get("user_capacity") or {}).get("bytes")
        cap_txt = f"{cap / 1e9:.0f} GB" if cap else "?"
        itens.append((f"{nome} - {modelo} ({cap_txt})", dev))
    return itens


# ---------------------------------------------------------------------------
# PARTE 2.1 - Automação: administrador, instalação do smartctl e plano B
# ---------------------------------------------------------------------------

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def hide_console():
    """Esconde a janela preta (cmd) se este programa foi aberto por duplo clique."""
    if os.name != "nt":
        return
    try:
        kernel = ctypes.windll.kernel32
        hwnd = kernel.GetConsoleWindow()
        if not hwnd:
            return
        pids = (ctypes.c_uint * 4)()
        if kernel.GetConsoleProcessList(pids, 4) <= 1:  # só este processo usa o console
            ctypes.windll.user32.ShowWindow(hwnd, 0)
    except Exception:
        pass


def ensure_admin():
    """No Windows, reabre o programa pedindo permissão de Administrador (janela do UAC)."""
    if os.name != "nt" or is_admin():
        return
    script = os.path.abspath(sys.argv[0])
    params = " ".join([f'"{script}"'] + [f'"{a}"' for a in sys.argv[1:]])
    exe = sys.executable
    pythonw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    if os.path.exists(pythonw):   # pythonw = Python sem janela de console
        exe = pythonw
    ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
    if ret > 32:      # reabriu como admin com sucesso: fecha esta cópia
        sys.exit()
    # se o usuário negou o UAC, segue sem admin (a leitura pode ficar limitada)


def try_install_smartctl():
    """Tenta instalar o smartmontools sozinho via winget (precisa de internet)."""
    if os.name != "nt" or not shutil.which("winget"):
        return False
    try:
        subprocess.run(
            ["winget", "install", "--id", "smartmontools.smartmontools", "-e",
             "--silent", "--accept-package-agreements", "--accept-source-agreements"],
            timeout=900, creationflags=subprocess.CREATE_NO_WINDOW)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return find_smartctl() is not None


def powershell_fallback_report():
    """Plano B sem instalar nada: usa o próprio Windows (Get-PhysicalDisk).
    Dá saúde e, em muitos discos, as horas de uso. Não detecta fake."""
    if os.name != "nt":
        return None
    cmd = ("Get-PhysicalDisk | ForEach-Object { $d=$_; "
           "$r=$d | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue; "
           "[pscustomobject]@{Modelo=$d.FriendlyName;Serial=$d.SerialNumber;Tipo=$d.MediaType;"
           "Tamanho=$d.Size;Saude=$d.HealthStatus;Horas=$r.PowerOnHours;Temp=$r.Temperature;"
           "Desgaste=$r.Wear;ErrosLeitura=$r.ReadErrorsTotal;ErrosEscrita=$r.WriteErrorsTotal} } "
           "| ConvertTo-Json")
    try:
        proc = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                              capture_output=True, text=True, timeout=90,
                              creationflags=subprocess.CREATE_NO_WINDOW)
        dados = json.loads(proc.stdout)
    except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError):
        return None
    if isinstance(dados, dict):
        dados = [dados]

    linhas = ["MODO SIMPLES (smartmontools não instalado) - informações limitadas.", ""]
    for d in dados:
        tam = f"{d['Tamanho'] / 1e9:.1f} GB" if d.get("Tamanho") else "Desconhecida"
        horas = d.get("Horas")
        linhas += [
            "=" * 60,
            f"DISCO: {d.get('Modelo') or 'Desconhecido'}",
            "=" * 60,
            f"Nº de série....: {(d.get('Serial') or 'Desconhecido').strip()}",
            f"Tipo...........: {d.get('Tipo') or 'Desconhecido'}",
            f"Capacidade.....: {tam}",
            f"SAÚDE (Windows): {d.get('Saude') or 'Desconhecida'}",
        ]
        if d.get("Temp") is not None:
            linhas.append(f"Temperatura....: {d['Temp']} °C")
        if d.get("Desgaste") is not None:
            linhas.append(f"Desgaste.......: {d['Desgaste']}%")
        if d.get("ErrosLeitura") or d.get("ErrosEscrita"):
            linhas.append(f"   ! Erros de leitura: {d.get('ErrosLeitura')} | escrita: {d.get('ErrosEscrita')}")
        linhas += [
            f"Horas de uso...: {format_hours(horas)}",
            f"Novo ou usado..: {classify_usage(horas, None)}",
            "AUTENTICIDADE..: Não dá para avaliar neste modo (instale o smartmontools)",
            "",
        ]
    return "\n".join(linhas)


def classify_usage(hours, power_cycles):
    """Classifica o disco como novo/usado com base nas horas ligado e nos ciclos de energia."""
    if hours is None:
        return "Não foi possível determinar (o disco não informou as horas de uso)"
    if hours <= 10 and (power_cycles is None or power_cycles <= 10):
        return "NOVO (praticamente zero uso)"
    if hours <= 100:
        return "SEMINOVO (pouquíssimo uso)"
    if hours <= 5000:
        return "USADO (uso leve a moderado)"
    if hours <= 20000:
        return "USADO (uso intenso)"
    return "MUITO USADO (fim de vida útil provável)"


def format_hours(hours):
    if hours is None:
        return "Indisponível"
    dias = hours / 24
    anos = dias / 365
    return f"{hours:,} h  (~{dias:.0f} dias ligado, ~{anos:.1f} anos)".replace(",", ".")


def analyze_drive(data):
    """Recebe o JSON do smartctl de UM disco e devolve um dicionário com o diagnóstico."""
    info = {}
    avisos_saude = []   # problemas de saúde
    suspeitas = []      # indícios de disco falsificado/adulterado

    modelo = data.get("model_name") or data.get("model_family")
    serial = data.get("serial_number")
    firmware = data.get("firmware_version")
    capacidade = (data.get("user_capacity") or {}).get("bytes")
    rotacao = data.get("rotation_rate")  # 0 = SSD; número = RPM do HD
    tipo_dispositivo = (data.get("device") or {}).get("type", "")
    is_nvme = "nvme_smart_health_information_log" in data or tipo_dispositivo == "nvme"

    info["modelo"] = modelo or "Desconhecido"
    info["serial"] = serial or "Desconhecido"
    info["firmware"] = firmware or "Desconhecido"
    info["capacidade"] = f"{capacidade / 1e9:.1f} GB" if capacidade else "Desconhecida"
    if is_nvme:
        info["tipo"] = "SSD NVMe"
    elif rotacao == 0:
        info["tipo"] = "SSD SATA"
    elif rotacao:
        info["tipo"] = f"HD mecânico ({rotacao} RPM)"
    else:
        info["tipo"] = "Desconhecido"

    horas = None
    ciclos = None
    attrs = {}

    if is_nvme:
        log = data.get("nvme_smart_health_information_log", {})
        horas = log.get("power_on_hours")
        ciclos = log.get("power_cycles")
        info["temperatura"] = log.get("temperature")
        usado_pct = log.get("percentage_used")
        spare = log.get("available_spare")
        if usado_pct is not None:
            info["desgaste"] = f"{usado_pct}% da vida útil consumida"
            if usado_pct >= 90:
                avisos_saude.append("Desgaste do SSD acima de 90%")
        if spare is not None and spare < 10:
            avisos_saude.append(f"Reserva de blocos baixa ({spare}%)")
        if log.get("critical_warning", 0) != 0:
            avisos_saude.append("O disco reportou 'critical warning'")
        if log.get("media_errors", 0) > 0:
            avisos_saude.append(f"{log['media_errors']} erro(s) de mídia")
    else:
        tabela = (data.get("ata_smart_attributes") or {}).get("table", [])
        for a in tabela:
            attrs[a["id"]] = a
        horas = (data.get("power_on_time") or {}).get("hours")
        ciclos = data.get("power_cycle_count")
        info["temperatura"] = (data.get("temperature") or {}).get("current")

        def raw(attr_id):
            a = attrs.get(attr_id)
            return a["raw"]["value"] if a else None

        realocados = raw(5)
        pendentes = raw(197)
        incorrigiveis = raw(198)
        if realocados:
            avisos_saude.append(f"{realocados} setor(es) realocado(s) (ID 5)")
        if pendentes:
            avisos_saude.append(f"{pendentes} setor(es) pendente(s) (ID 197)")
        if incorrigiveis:
            avisos_saude.append(f"{incorrigiveis} setor(es) incorrigível(is) (ID 198)")

        # Atributos abaixo do limite de falha (valor <= threshold)
        for a in tabela:
            if a.get("thresh", 0) > 0 and a.get("value", 255) <= a["thresh"]:
                avisos_saude.append(f"Atributo '{a['name']}' abaixo do limite de falha")

        # --- Indícios de adulteração (SATA) ---
        if horas is not None and horas <= 10 and (realocados or pendentes or incorrigiveis):
            suspeitas.append("Horas de uso ~0, mas há setores ruins: incoerente "
                             "(contador de horas possivelmente zerado)")
        if horas is not None and ciclos is not None and ciclos > 50 and horas < ciclos / 4:
            suspeitas.append("Muitos ciclos de energia para tão poucas horas ligado: incoerente")
        if tabela and all(a["raw"]["value"] == 0 for a in tabela if a["id"] in (5, 9, 12)):
            suspeitas.append("Contadores principais (horas/ciclos) todos zerados")

    # Status geral do SMART
    passou = (data.get("smart_status") or {}).get("passed")
    if passou is False:
        avisos_saude.insert(0, "O teste geral do SMART REPROVOU")

    # --- Indícios de adulteração (gerais) ---
    if not modelo or modelo.lower() in ("unknown", "generic", "disk", "unknown model"):
        suspeitas.append("Modelo ausente ou genérico")
    if not serial or len(serial.strip()) < 4:
        suspeitas.append("Número de série ausente ou muito curto")
    if capacidade and capacidade < 1e9:
        suspeitas.append("Capacidade reportada absurdamente pequena")
    if "USB" in str(data.get("device", {}).get("protocol", "")).upper() \
            or "usb" in tipo_dispositivo.lower():
        suspeitas.append("Disco em adaptador USB: alguns adaptadores escondem/alteram dados do SMART")
    if not horas and not attrs and not is_nvme:
        suspeitas.append("O disco não expôs atributos SMART (comum em fakes ou adaptadores)")

    # Saúde final
    if passou is False or any("REPROVOU" in a or "abaixo do limite" in a for a in avisos_saude):
        saude = "CRÍTICA - faça backup agora!"
    elif avisos_saude:
        saude = "ALERTA - há sinais de desgaste/defeito"
    elif passou is True:
        saude = "SAUDÁVEL"
    else:
        saude = "Não foi possível determinar"

    info["saude"] = saude
    info["avisos"] = avisos_saude
    info["horas"] = horas
    info["ciclos"] = ciclos
    info["uso"] = classify_usage(horas, ciclos)

    if len(suspeitas) >= 2:
        info["autenticidade"] = "SUSPEITO - vários indícios de adulteração/fake"
    elif len(suspeitas) == 1:
        info["autenticidade"] = "ATENÇÃO - 1 indício estranho, vale investigar"
    else:
        info["autenticidade"] = "Nenhum indício de fake encontrado (não é garantia)"
    info["suspeitas"] = suspeitas
    return info


def build_smart_report(only_dev=None):
    """Monta o relatório SMART do disco escolhido (ou de todos, se only_dev=None)."""
    if not find_smartctl():
        simples = powershell_fallback_report()
        if simples:
            return simples
        return ("smartctl não encontrado e o modo simples do Windows também falhou.\n\n"
                "Instale o smartmontools:\n"
                "  https://www.smartmontools.org/wiki/Download\n"
                "Depois reabra este programa.")

    drives = [only_dev] if only_dev else list_drives()
    if not drives:
        return ("Nenhum disco encontrado pelo smartctl.\n"
                "Tente executar o programa como Administrador.")

    linhas = []
    for dev in drives:
        nome = dev.get("name")
        tipo = dev.get("type")
        args = ["-a", "--json"]
        if tipo:
            args += ["-d", tipo]
        args.append(nome)
        data = run_smartctl(args)

        linhas.append("=" * 60)
        linhas.append(f"DISCO: {nome}")
        linhas.append("=" * 60)
        if not data:
            linhas.append("Não foi possível ler os dados deste disco (tente como Administrador).\n")
            continue

        r = analyze_drive(data)
        linhas.append(f"Modelo.........: {r['modelo']}")
        linhas.append(f"Nº de série....: {r['serial']}")
        linhas.append(f"Firmware.......: {r['firmware']}")
        linhas.append(f"Tipo...........: {r['tipo']}")
        linhas.append(f"Capacidade.....: {r['capacidade']}")
        if r.get("temperatura") is not None:
            linhas.append(f"Temperatura....: {r['temperatura']} °C")
        linhas.append("")
        linhas.append(f"SAÚDE..........: {r['saude']}")
        if r.get("desgaste"):
            linhas.append(f"Desgaste.......: {r['desgaste']}")
        for aviso in r["avisos"]:
            linhas.append(f"   ! {aviso}")
        linhas.append("")
        linhas.append(f"Horas de uso...: {format_hours(r['horas'])}")
        linhas.append(f"Ligou/desligou.: {r['ciclos'] if r['ciclos'] is not None else 'Indisponível'} vezes")
        linhas.append(f"Novo ou usado..: {r['uso']}")
        linhas.append("")
        linhas.append(f"AUTENTICIDADE..: {r['autenticidade']}")
        for s in r["suspeitas"]:
            linhas.append(f"   ? {s}")
        linhas.append("")

    linhas.append("AVISO: 'novo/usado' e 'original/fake' são ESTIMATIVAS baseadas no SMART.")
    linhas.append("Vendedores desonestos podem zerar o contador de horas. Para confirmar a")
    linhas.append("capacidade real, teste com o H2testw (Windows) ou f3 (Linux).")
    return "\n".join(linhas)


# ---------------------------------------------------------------------------
# PARTE 3 - Teste de capacidade (equivalente ao H2testw)
# Grava dados de teste no espaço livre, lê de volta e confere. Se o disco for
# falso (capacidade maior que a real), os dados voltam ao início e se sobrepõem.
# ---------------------------------------------------------------------------

BLOCK = 1024 * 1024          # 1 MiB por bloco
BLOCKS_PER_FILE = 1024       # 1 GiB por arquivo de teste
_MUL = 2654435761
_ADD = 0x9E3779B97F4A7C15
_MASK = (1 << 64) - 1
_bases = None


def _chk(i):
    return ((i + 1) * _MUL + _ADD) & _MASK


def make_block(i):
    """Bloco de 1 MiB único para a posição i (cabeçalho com índice + dados pseudoaleatórios)."""
    global _bases
    if _bases is None:
        _bases = []
        for k in range(8):
            r = random.Random(7919 + k)
            _bases.append(r.getrandbits(8 * BLOCK).to_bytes(BLOCK, "little"))
    return struct.pack("<QQ", i, _chk(i)) + _bases[i % 8][16:]


def inspect_block(data, esperado):
    """Retorna ('ok'|'overwritten'|'corrupt', índice_encontrado)."""
    if data == make_block(esperado):
        return "ok", None
    if len(data) >= 16:
        idx, chk = struct.unpack_from("<QQ", data)
        if chk == _chk(idx) and idx != esperado:
            return "overwritten", idx   # é um bloco válido, mas de OUTRA posição
    return "corrupt", None


_k32_cache = None


def _k32():
    global _k32_cache
    if _k32_cache is None:
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                  wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k.WriteFile.restype = wintypes.BOOL
        k.WriteFile.argtypes = [wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
                                ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
        k.ReadFile.restype = wintypes.BOOL
        k.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD,
                               ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        k.VirtualAlloc.restype = ctypes.c_void_p
        k.VirtualAlloc.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
        k.VirtualFree.argtypes = [ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD]
        _k32_cache = k
    return _k32_cache


class RawFile:
    """Arquivo lido/escrito em blocos de 1 MiB. No Windows usa E/S direta (sem cache do sistema),
    para o teste enxergar o disco de verdade e não a memória RAM."""

    def __init__(self, path, write):
        self.write_mode = write
        self.h = None
        self.f = None
        self.buf = None
        if os.name == "nt":
            try:
                self._open_windows(path, write)
            except OSError:
                self.h = None
        if self.h is None:
            self.f = open(path, "wb" if write else "rb", buffering=0)
        self.direct = self.h is not None

    def _open_windows(self, path, write):
        k = _k32()
        acesso = 0x40000000 if write else 0x80000000          # GENERIC_WRITE / GENERIC_READ
        disp = 2 if write else 3                               # CREATE_ALWAYS / OPEN_EXISTING
        flags = 0x20000000 | (0x80000000 if write else 0)      # NO_BUFFERING (+ WRITE_THROUGH)
        h = k.CreateFileW(path, acesso, 0, None, disp, flags, None)
        if h is None or h == ctypes.c_void_p(-1).value:
            raise OSError(ctypes.get_last_error(), "CreateFile falhou")
        buf = k.VirtualAlloc(None, BLOCK, 0x3000, 0x04)        # memória alinhada (exigida pelo modo direto)
        if not buf:
            k.CloseHandle(h)
            raise OSError("VirtualAlloc falhou")
        self.h, self.buf = h, buf

    def write(self, data):
        if self.h:
            from ctypes import wintypes
            ctypes.memmove(self.buf, data, BLOCK)
            n = wintypes.DWORD(0)
            ok = _k32().WriteFile(self.h, self.buf, BLOCK, ctypes.byref(n), None)
            if not ok or n.value != BLOCK:
                raise OSError(ctypes.get_last_error(), "Erro ao gravar no disco")
        else:
            self.f.write(data)

    def read(self):
        if self.h:
            from ctypes import wintypes
            n = wintypes.DWORD(0)
            ok = _k32().ReadFile(self.h, self.buf, BLOCK, ctypes.byref(n), None)
            if not ok:
                raise OSError(ctypes.get_last_error(), "Erro ao ler do disco")
            return ctypes.string_at(self.buf, n.value) if n.value else b""
        return self.f.read(BLOCK)

    def close(self):
        try:
            if self.h:
                _k32().CloseHandle(self.h)
                _k32().VirtualFree(self.buf, 0, 0x8000)
                self.h = None
            elif self.f:
                if self.write_mode:
                    self.f.flush()
                    os.fsync(self.f.fileno())
                self.f.close()
                self.f = None
        except OSError:
            pass


def run_capacity_test(folder, total_blocks, progress, cancel):
    """Grava total_blocks blocos de 1 MiB em folder, lê de volta e confere. Devolve um dicionário."""
    res = {"pedido": total_blocks, "gravados": 0, "ok": 0, "sobrescritos": 0, "corrompidos": 0,
           "primeiro_erro": None, "cap_estimada": None, "erro_escrita": None, "erro_leitura": None,
           "vel_escrita": None, "vel_leitura": None, "direto": True,
           "cancelado": False, "erro_setup": None}
    test_dir = os.path.join(folder, "H2T_TESTE")
    try:
        os.makedirs(test_dir, exist_ok=True)
    except OSError as e:
        res["erro_setup"] = str(e)
        return res

    caminhos = []
    try:
        # ---------------- ESCRITA ----------------
        inicio = time.time()
        i = 0
        parar = False
        n_arquivos = -(-total_blocks // BLOCKS_PER_FILE)
        for fi in range(n_arquivos):
            if parar:
                break
            caminho = os.path.join(test_dir, f"{fi + 1}.h2w")
            caminhos.append(caminho)
            try:
                rf = RawFile(caminho, True)
            except OSError as e:
                res["erro_escrita"] = str(e)
                break
            res["direto"] = res["direto"] and rf.direct
            try:
                for _ in range(min(BLOCKS_PER_FILE, total_blocks - i)):
                    if cancel.is_set():
                        res["cancelado"] = True
                        parar = True
                        break
                    rf.write(make_block(i))
                    i += 1
                    progress("write", i, total_blocks, inicio)
            except OSError as e:
                res["erro_escrita"] = str(e)
                parar = True
            finally:
                rf.close()
        res["gravados"] = i
        if i:
            res["vel_escrita"] = i / max(time.time() - inicio, 0.001)

        # ---------------- LEITURA / CONFERÊNCIA ----------------
        if i > 0 and not res["cancelado"]:
            inicio = time.time()
            conferidos = 0
            for fi, caminho in enumerate(caminhos):
                if res["cancelado"] or res["erro_leitura"]:
                    break
                esperados = min(BLOCKS_PER_FILE, i - fi * BLOCKS_PER_FILE)
                if esperados <= 0:
                    break
                try:
                    rf = RawFile(caminho, False)
                except OSError as e:
                    res["erro_leitura"] = str(e)
                    break
                try:
                    for k in range(esperados):
                        if cancel.is_set():
                            res["cancelado"] = True
                            break
                        j = fi * BLOCKS_PER_FILE + k
                        dados = rf.read()
                        if len(dados) != BLOCK:
                            veredito = "corrupt"
                        else:
                            veredito, idx = inspect_block(dados, j)
                        if veredito == "ok":
                            res["ok"] += 1
                        else:
                            res["sobrescritos" if veredito == "overwritten" else "corrompidos"] += 1
                            if res["primeiro_erro"] is None:
                                res["primeiro_erro"] = j
                            if veredito == "overwritten" and res["cap_estimada"] is None and idx > j:
                                res["cap_estimada"] = idx - j   # o disco "dá a volta" a cada X MB
                        conferidos += 1
                        progress("read", conferidos, i, inicio)
                except OSError as e:
                    res["erro_leitura"] = str(e)
                finally:
                    rf.close()
            if conferidos:
                res["vel_leitura"] = conferidos / max(time.time() - inicio, 0.001)
    finally:
        for c in caminhos:
            try:
                os.remove(c)
            except OSError:
                pass
        try:
            os.rmdir(test_dir)
        except OSError:
            pass
    return res


def format_capacity_report(res, folder, completo):
    """Transforma o resultado do teste em texto para a tela."""
    if res["erro_setup"]:
        return f"Não consegui criar a pasta de teste em '{folder}':\n{res['erro_setup']}"

    ruins = res["sobrescritos"] + res["corrompidos"]
    L = ["=" * 60, "TESTE DE CAPACIDADE (estilo H2testw)", "=" * 60,
         f"Local testado.......: {folder}",
         f"Tamanho pedido......: {res['pedido']} MB",
         f"Gravado.............: {res['gravados']} MB"]
    if res["vel_escrita"]:
        L.append(f"Velocidade escrita..: {res['vel_escrita']:.1f} MB/s")
    if res["vel_leitura"]:
        L.append(f"Velocidade leitura..: {res['vel_leitura']:.1f} MB/s")
    L.append(f"Blocos corretos.....: {res['ok']} MB")
    if res["sobrescritos"]:
        L.append(f"Dados sobrescritos..: {res['sobrescritos']} MB   <-- sinal clássico de capacidade FALSA")
    if res["corrompidos"]:
        L.append(f"Dados corrompidos...: {res['corrompidos']} MB")
    if res["cap_estimada"]:
        L.append(f"Capacidade real est.: ~{res['cap_estimada']} MB do espaço livre testado")
    elif res["primeiro_erro"] is not None:
        L.append(f"Primeiro erro em....: ~{res['primeiro_erro']} MB do espaço testado")
    L.append("")

    if res["cancelado"]:
        L.append("RESULTADO: teste CANCELADO - resultado parcial, não conclusivo.")
    elif ruins:
        L.append("RESULTADO: PROBLEMA ENCONTRADO!")
        if res["sobrescritos"]:
            if res["cap_estimada"]:
                L.append(f"Só cabem de verdade ~{res['cap_estimada']} MB no espaço livre testado: depois disso "
                         "o disco volta ao início e sobrescreve os dados anteriores.")
            else:
                L.append("Os dados novos sobrescreveram dados antigos do próprio teste.")
            L.append("Esse é o comportamento típico de disco/pendrive/cartão com capacidade FALSA.")
        else:
            L.append("Os dados lidos não são iguais aos gravados. Pode ser disco FALSO, defeito, "
                     "mau contato ou cabo/adaptador ruim.")
    elif res["erro_escrita"]:
        L.append(f"RESULTADO: a gravação parou antes do previsto ({res['erro_escrita']}).")
        L.append("Pode ser disco cheio, proteção contra gravação ou defeito.")
    elif res["erro_leitura"]:
        L.append(f"RESULTADO: erro ao ler de volta ({res['erro_leitura']}). Possível defeito.")
    elif completo:
        L.append("RESULTADO: OK - todo o espaço livre foi gravado e lido sem nenhum erro.")
    else:
        L.append(f"RESULTADO: OK nos {res['gravados']} MB testados, MAS isso não prova que o disco é original.")
        L.append("Discos falsos costumam falhar só depois da capacidade real. Para ter certeza,")
        L.append("repita com a opção 'Todo o espaço livre'.")

    if not res["direto"]:
        L.append("")
        L.append("Obs.: o modo de leitura direta não ficou disponível; o cache do sistema pode ter")
        L.append("deixado o resultado otimista em testes pequenos.")
    return "\n".join(L)


# ---------------------------------------------------------------------------
# Interface gráfica
# ---------------------------------------------------------------------------

def show_text(text):
    text_result.delete(1.0, END)
    text_result.insert(END, text)


def on_analyze():
    """Analisa o diretório e exibe o relatório de espaço."""
    path = entry_path.get()

    if not path:
        messagebox.showerror("Erro", "Por favor, escolha ou digite o caminho do disco/pasta.")
        return
    threshold = 100.0  # arquivos acima de 100 MB entram na lista de "grandes"

    show_text("Analisando, aguarde...")
    root.update_idletasks()

    result = print_report(path, threshold)
    total_gb, used_gb, free_gb, space_status = check_disk_space(path)
    result += (f"\n\nEspaço do Disco:\n"
               f"Espaço Total: {total_gb:.2f} GB\n"
               f"Espaço Usado: {used_gb:.2f} GB\n"
               f"Espaço Livre: {free_gb:.2f} GB\n"
               f"Situação do espaço: {space_status}\n"
               f"(Para saber a saúde real do HD, use o botão 'Saúde do HD (SMART)')")
    show_text(result)


TODOS = "Todos os discos"
drive_map = {}  # texto do menu -> dispositivo do smartctl


def apply_drive_list(itens):
    """Atualiza o menu de discos (roda na thread principal)."""
    drive_map.clear()
    for label, dev in itens:
        drive_map[label] = dev
    atual = combo_disk.get()
    combo_disk["values"] = [TODOS] + [label for label, _ in itens]
    combo_disk.set(atual if atual in drive_map else TODOS)


def refresh_drives(then_run=False):
    """Procura os discos conectados e preenche o menu."""
    btn_smart.config(state=DISABLED)
    btn_refresh.config(state=DISABLED)

    def worker():
        try:
            itens = list_drive_labels()
        except Exception:
            itens = []

        def apply():
            apply_drive_list(itens)
            btn_smart.config(state=NORMAL)
            btn_refresh.config(state=NORMAL)
            if then_run:
                on_smart()
        root.after(0, apply)

    threading.Thread(target=worker, daemon=True).start()


def on_choose_folder():
    """Abre a janela para escolher a pasta/disco a analisar (espaço e arquivos grandes)."""
    pasta = filedialog.askdirectory(title="Escolha o disco ou a pasta")
    if pasta:
        entry_path.delete(0, END)
        entry_path.insert(0, os.path.normpath(pasta))


def on_smart():
    """Roda a leitura SMART do disco escolhido, em outra thread para a janela não travar."""
    selecionado = drive_map.get(combo_disk.get())  # None = todos os discos

    instalar = False
    if (not find_smartctl() and os.name == "nt" and shutil.which("winget")
            and not getattr(on_smart, "ja_perguntou", False)):
        on_smart.ja_perguntou = True
        instalar = messagebox.askyesno(
            "Instalar componente",
            "Para uma leitura completa (e detectar fake) preciso do smartmontools.\n"
            "Posso instalar automaticamente agora (precisa de internet)?\n\n"
            "Se disser Não, uso o modo simples do Windows.")

    btn_smart.config(state=DISABLED)
    show_text("Instalando componente e lendo discos, aguarde..." if instalar
              else "Lendo dados SMART, aguarde...")

    def worker():
        try:
            if instalar and try_install_smartctl():
                itens = list_drive_labels()
                root.after(0, lambda: apply_drive_list(itens))
            report = build_smart_report(selecionado)
        except Exception as e:  # nunca deixar a thread morrer calada
            report = f"Erro inesperado ao ler o SMART: {e}"
        root.after(0, lambda: (show_text(report), btn_smart.config(state=NORMAL)))

    threading.Thread(target=worker, daemon=True).start()


SIZES_MB = {"1 GB": 1024, "2 GB": 2048, "4 GB": 4096, "8 GB": 8192, "Todo o espaço livre": None}
cancel_event = threading.Event()


def set_busy(busy):
    estado = DISABLED if busy else NORMAL
    btn_capacity.config(state=estado)
    btn_smart.config(state=estado)
    btn_analyze.config(state=estado)
    btn_cancel.config(state=NORMAL if busy else DISABLED)


def on_capacity():
    """Teste de capacidade (estilo H2testw) no disco/pasta escolhido."""
    path = entry_path.get().strip()
    if not path or not os.path.isdir(path):
        messagebox.showerror("Erro", "Escolha primeiro o disco ou a pasta no campo de cima "
                                     "(botão 'Escolher...').")
        return
    try:
        livre = shutil.disk_usage(path).free
    except OSError as e:
        messagebox.showerror("Erro", f"Não consegui ler o disco: {e}")
        return

    disponivel = max(0, (livre - 128 * 1024 * 1024) // BLOCK)   # deixa 128 MB de folga
    escolha = combo_size.get()
    pedido = SIZES_MB.get(escolha)
    completo = pedido is None
    drive = os.path.splitdrive(os.path.abspath(path))[0].upper()
    if completo and os.name == "nt" and drive == os.environ.get("SystemDrive", "C:").upper():
        messagebox.showerror("Erro", "Por segurança, o teste de 'Todo o espaço livre' não é permitido "
                                     "no disco do Windows. Escolha um tamanho fixo ou outro disco.")
        return
    total = disponivel if completo else min(pedido, disponivel)
    if total < 1:
        messagebox.showerror("Erro", "Não há espaço livre suficiente para o teste.")
        return

    ok = messagebox.askyesno(
        "Confirmar teste",
        f"O teste vai gravar {total / 1024:.1f} GB de dados de teste em {drive or path}, "
        "ler tudo de volta e depois apagar os arquivos de teste.\n\n"
        "Pode demorar de minutos a horas, conforme o tamanho e a velocidade do disco.\n\n"
        "IMPORTANTE: se o disco for FALSO, gravar além da capacidade real pode sobrescrever "
        "arquivos que já estão nele. Se houver algo importante, faça backup antes.\n\n"
        "Continuar?")
    if not ok:
        return

    cancel_event.clear()
    set_busy(True)
    progress_bar.config(value=0)
    label_progress.config(text="0.0%  -  Iniciando...")
    show_text("Teste de capacidade em andamento...\n"
              "Você pode cancelar a qualquer momento; os arquivos de teste são apagados no final.")

    def progress(fase, feitos, total_fase, t_inicio):
        agora = time.time()
        if feitos != total_fase and agora - progress.ultimo < 0.4:
            return
        progress.ultimo = agora
        vel = feitos / max(agora - t_inicio, 0.001)
        pct = (0 if fase == "write" else 50) + 50 * feitos / max(total_fase, 1)
        etapa = "Gravando (etapa 1/2)" if fase == "write" else "Verificando (etapa 2/2)"
        texto = f"{pct:.1f}%  -  {etapa}: {feitos}/{total_fase} MB  ({vel:.1f} MB/s)"
        root.after(0, lambda: (progress_bar.config(value=pct), label_progress.config(text=texto)))
    progress.ultimo = 0

    def worker():
        try:
            res = run_capacity_test(path, total, progress, cancel_event)
            report = format_capacity_report(res, path, completo)
        except Exception as e:
            report = f"Erro durante o teste: {e}"

        def finish():
            show_text(report)
            set_busy(False)
            label_progress.config(text="Teste cancelado." if cancel_event.is_set()
                                  else "100%  -  Teste finalizado.")
            if not cancel_event.is_set():
                progress_bar.config(value=100)
        root.after(0, finish)

    threading.Thread(target=worker, daemon=True).start()


hide_console()
ensure_admin()

root = Tk()
root.report_callback_exception = lambda *exc: messagebox.showerror(
    "Erro inesperado", "".join(traceback.format_exception(*exc)))
root.title("Analisador de Disco")

# --- Espaço em disco / arquivos grandes ---
Label(root, text="Disco ou pasta para analisar o espaço:").pack(pady=5)
frame_path = Frame(root)
frame_path.pack(pady=5)
entry_path = Entry(frame_path, width=50)
entry_path.pack(side=LEFT, padx=5)
Button(frame_path, text="Escolher...", command=on_choose_folder).pack(side=LEFT)

# --- Saúde do disco (SMART) ---
Label(root, text="Disco para ver a saúde (SMART):").pack(pady=5)
frame_disk = Frame(root)
frame_disk.pack(pady=5)
combo_disk = ttk.Combobox(frame_disk, width=60, state="readonly", values=[TODOS])
combo_disk.set(TODOS)
combo_disk.pack(side=LEFT, padx=5)
btn_refresh = Button(frame_disk, text="Atualizar lista", command=refresh_drives)
btn_refresh.pack(side=LEFT)

frame_btns = Frame(root)
frame_btns.pack(pady=10)
btn_analyze = Button(frame_btns, text="Analisar espaço", command=on_analyze)
btn_analyze.pack(side=LEFT, padx=5)
btn_smart = Button(frame_btns, text="Saúde do HD (SMART)", command=on_smart)
btn_smart.pack(side=LEFT, padx=5)

# --- Teste de capacidade (estilo H2testw) ---
Label(root, text="Teste de capacidade (estilo H2testw) no disco/pasta escolhido acima:").pack(pady=(10, 2))
frame_cap = Frame(root)
frame_cap.pack(pady=5)
combo_size = ttk.Combobox(frame_cap, width=22, state="readonly", values=list(SIZES_MB.keys()))
combo_size.set("1 GB")
combo_size.pack(side=LEFT, padx=5)
btn_capacity = Button(frame_cap, text="Testar capacidade", command=on_capacity)
btn_capacity.pack(side=LEFT, padx=5)
btn_cancel = Button(frame_cap, text="Cancelar", command=cancel_event.set, state=DISABLED)
btn_cancel.pack(side=LEFT, padx=5)
progress_bar = ttk.Progressbar(root, length=500, maximum=100)
progress_bar.pack(pady=2)
label_progress = Label(root, text="", font=("Segoe UI", 10, "bold"))
label_progress.pack()

text_result = Text(root, width=90, height=22)
text_result.pack(pady=10)

root.after(500, lambda: refresh_drives(then_run=True))  # já começa sozinho
root.mainloop()
